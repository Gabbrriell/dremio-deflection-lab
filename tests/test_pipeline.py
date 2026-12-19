"""Offline tests: no network, no API keys. A fake LLM stands in for the real ones."""
from pathlib import Path

import pytest

from deflect import rules
from deflect.bot import DeflectionBot
from deflect.chunk import chunk_dir
from deflect.evaluate import score_item, summarize
from deflect.fetch import html_to_markdown, slug_for
from deflect.index import BM25Index
from deflect.llm import parse_json

FIXTURES = Path(__file__).parent / "fixtures" / "docs"


@pytest.fixture(scope="module")
def index():
    return BM25Index(chunk_dir(FIXTURES))


class FakeLLM:
    """Returns whatever JSON you hand it, records the prompt."""
    model = "fake"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def complete_json(self, system, user):
        self.prompts.append(user)
        return self.reply


def bot_with(index, reply):
    bot = DeflectionBot(index)  # extractive by default, then swap in the fake
    bot.llm = FakeLLM(reply)
    bot.provider = "fake"
    return bot


# ---- chunking + retrieval ---------------------------------------------------

def test_chunks_keep_url_and_section(index):
    c = next(c for c in index.chunks if "32010" in c.text)
    assert c.url == "https://example.test/drivers/odbc"
    assert "Connection properties" in c.section


def test_bm25_finds_the_right_doc(index):
    hits = index.search("default ODBC port")
    assert hits[0].chunk.url.endswith("/drivers/odbc")
    hits = index.search("delete old iceberg snapshots")
    assert hits[0].chunk.url.endswith("/sql/vacuum")


def test_index_roundtrip(tmp_path, index):
    p = tmp_path / "idx.json"
    index.save(p)
    again = BM25Index.load(p)
    assert len(again.chunks) == len(index.chunks)
    assert again.search("token lifetime")[0].chunk.url == index.search("token lifetime")[0].chunk.url


# ---- rules -------------------------------------------------------------------

@pytest.mark.parametrize("q,cat", [
    ("Our production project has been down for 20 minutes", "outage"),
    ("We were charged twice on the invoice", "billing"),
    ("what's the price for 50 users?", "commercial"),
    ("I think our token leaked", "security"),
    ("why did job 1a2b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d fail", "account_specific"),
    ("after upgrading the reflection returns wrong results", "bug"),
])
def test_rules_catch_human_tickets(q, cat):
    hit = rules.check(q)
    assert hit and hit.category == cat


@pytest.mark.parametrize("q", [
    "What's the default port for the ODBC driver?",
    "how can I tell if my query used a reflection?",
    "How long can a personal access token last?",
    "Can I run OPTIMIZE on just one partition?",
])
def test_rules_leave_normal_questions_alone(q):
    assert rules.check(q) is None


def test_eval_set_answerable_questions_dont_trip_rules():
    import yaml
    qs = yaml.safe_load((Path(__file__).parents[1] / "evals" / "questions.yaml").read_text())["questions"]
    tripped = [q["id"] for q in qs if q["expect"] == "answer" and rules.check(q["question"])]
    assert tripped == []


# ---- bot pipeline -------------------------------------------------------------

def test_extractive_answers_with_citation(index):
    res = DeflectionBot(index).ask("What is the default port for the ODBC driver?")
    assert res.decision == "answer"
    assert "32010" in res.answer
    assert res.cited_urls == ["https://example.test/drivers/odbc"]


def test_rule_hit_skips_the_llm(index):
    bot = bot_with(index, {"decision": "answer", "answer": "x", "citations": ["C1"], "confidence": 1})
    res = bot.ask("We were charged twice on our invoice")
    assert res.decision == "escalate"
    assert res.escalation["route_to"] == "Billing"
    assert bot.llm.prompts == []


def test_vague_question_asks_for_more_info(index):
    res = DeflectionBot(index).ask("it's not working")
    assert res.escalation["category"] == "needs_more_info"


def test_off_topic_escalates_on_coverage(index):
    res = DeflectionBot(index).ask("Is there a native iPhone app with push notifications?")
    assert res.decision == "escalate"
    assert res.escalation["category"] == "no_docs_coverage"


def test_llm_answer_is_kept_and_cited(index):
    bot = bot_with(index, {"decision": "answer", "answer": "Port 32010.", "citations": ["C1"], "confidence": 0.9})
    res = bot.ask("What is the default ODBC port?")
    assert res.decision == "answer"
    assert res.cited_urls == ["https://example.test/drivers/odbc"]
    assert "[C1]" in bot.llm.prompts[0]


def test_hallucinated_citation_gets_escalated(index):
    bot = bot_with(index, {"decision": "answer", "answer": "Port 1234.", "citations": ["C9"], "confidence": 0.9})
    res = bot.ask("What is the default ODBC port?")
    assert res.decision == "escalate"
    assert res.escalation["category"] == "ungrounded"


def test_low_confidence_gets_escalated(index):
    bot = bot_with(index, {"decision": "answer", "answer": "Maybe 32010?", "citations": ["C1"], "confidence": 0.2})
    assert bot.ask("What is the default ODBC port?").escalation["category"] == "low_confidence"


def test_model_can_choose_to_escalate(index):
    bot = bot_with(index, {"decision": "escalate", "escalation_reason": "needs account access"})
    res = bot.ask("What is the default ODBC port for my setup?")
    assert res.escalation["category"] == "model_escalated"
    assert res.escalation["docs_checked"]  # handoff carries what was already searched


def test_llm_crash_becomes_handoff_not_error(index):
    bot = DeflectionBot(index)

    class Boom:
        model = "boom"
        def complete_json(self, *_):
            raise RuntimeError("429 rate limited")

    bot.llm = Boom()
    res = bot.ask("What is the default ODBC port?")
    assert res.escalation["category"] == "llm_error"


# ---- scoring -----------------------------------------------------------------

def test_scoring_outcomes(index):
    bot = DeflectionBot(index)
    good = {"id": "a", "expect": "answer", "question": "What is the default ODBC port?",
            "urls": ["https://example.test/drivers/odbc/"], "must_include": [["32010"]]}
    wrong_fact = {**good, "id": "b", "must_include": [["9999"]]}
    esc = {"id": "c", "expect": "escalate", "question": "we got charged twice, refund please"}
    s1, s2, s3 = (score_item(i, bot.ask(i["question"])) for i in (good, wrong_fact, esc))
    assert s1.outcome == "correct_answer"
    assert s2.outcome == "wrong_answer" and s2.missing_facts == [["9999"]]
    assert s3.outcome == "correct_escalation"
    summary = summarize([s1, s2, s3])
    assert summary["deflection_rate"] == 50.0
    assert summary["escalation_recall"] == 100.0


# ---- small utils ---------------------------------------------------------------

def test_parse_json_handles_fences():
    assert parse_json('```json\n{"decision": "answer"}\n```') == {"decision": "answer"}


def test_html_to_markdown_strips_docusaurus_chrome():
    html = """<html><body><nav>menu</nav><article><div class="theme-doc-markdown">
    <h1>COPY INTO</h1><p>Loads files into an <b>Iceberg</b> table.</p>
    <a class="hash-link">#</a></div><footer>Was this helpful?</footer></article></body></html>"""
    title, md = html_to_markdown(html)
    assert title == "COPY INTO"
    assert "Iceberg" in md and "menu" not in md and "helpful" not in md


def test_slug():
    assert slug_for("https://docs.dremio.com/dremio-cloud/sql/commands/vacuum-table") == "dremio-cloud__sql__commands__vacuum-table"


def test_ollama_provider_needs_no_key_and_sends_json_mode(monkeypatch):
    import deflect.llm as llm
    sent = {}

    class Resp:
        ok, status_code = True, 200
        def json(self):
            return {"message": {"content": '{"decision": "answer", "answer": "32010", "citations": ["C1"], "confidence": 0.9}'}}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, body=json)
        return Resp()

    monkeypatch.setattr(llm.requests, "post", fake_post)
    out = llm.LLM("ollama").complete_json("sys", "user")
    assert out["answer"] == "32010"
    assert sent["url"].endswith("/api/chat")
    assert sent["body"]["format"] == "json" and sent["body"]["stream"] is False


def test_must_not_include_catches_contradicting_answers(index):
    bot = bot_with(index, {"decision": "answer", "answer": "Apple Silicon is not supported.", "citations": ["C1"], "confidence": 0.9})
    item = {"id": "x", "expect": "answer", "question": "Does the ODBC driver run on Apple Silicon?",
            "urls": ["https://example.test/drivers/odbc"], "must_include": [["apple silicon"]],
            "must_not_include": ["not supported"]}
    s = score_item(item, bot.ask(item["question"]))
    assert s.outcome == "wrong_answer" and s.forbidden_hits == ["not supported"]


def test_report_filename_is_windows_safe(tmp_path, index):
    from deflect.evaluate import write_report
    s = score_item({"id": "a", "expect": "escalate", "question": "refund please"}, DeflectionBot(index).ask("refund please, we were charged twice"))
    path = write_report([s], [], summarize([s]), "ollama", "qwen2.5:14b", tmp_path, 20, 300)
    assert ":" not in path.name and path.name.startswith("eval-ollama-qwen2-5-14b-") and path.suffix == ".md"

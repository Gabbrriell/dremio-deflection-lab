"""Score the bot against a labeled question set.

Scoring is deterministic on purpose (no LLM-as-judge), so a number moving means the
bot changed, not the judge's mood:
  - answer items pass if the bot answered, cited one of the expected pages, and the
    answer contains every required fact (each fact can have a few accepted phrasings)
  - escalate items pass if the bot escalated
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .bot import DeflectionBot, Result


def _norm(url: str) -> str:
    return url.rstrip("/").split("#")[0].lower()


@dataclass
class ItemScore:
    id: str
    question: str
    expected: str
    decision: str
    outcome: str  # correct_answer | wrong_answer | missed_deflection | correct_escalation | bad_deflection
    cited_expected: bool | None = None
    missing_facts: list[list[str]] = field(default_factory=list)
    forbidden_hits: list[str] = field(default_factory=list)
    retrieval_hit: bool | None = None
    escalation_category: str | None = None
    answer: str = ""
    latency_ms: int = 0


def load_questions(path: Path) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]


def score_item(item: dict, res: Result) -> ItemScore:
    expected = item["expect"]
    s = ItemScore(item["id"], item["question"], expected, res.decision, "", answer=res.answer,
                  latency_ms=res.latency_ms)
    s.escalation_category = (res.escalation or {}).get("category")
    if expected == "answer":
        exp_urls = {_norm(u) for u in item.get("urls", [])}
        s.retrieval_hit = any(_norm(r["url"]) in exp_urls for r in res.retrieved) if res.retrieved else False
        if res.decision != "answer":
            s.outcome = "missed_deflection"
            return s
        s.cited_expected = any(_norm(u) in exp_urls for u in res.cited_urls)
        text = res.answer.lower()
        s.missing_facts = [grp for grp in item.get("must_include", []) if not any(alt.lower() in text for alt in grp)]
        # catches answers that say the opposite of the docs ("not supported" when it is)
        s.forbidden_hits = [alt for alt in item.get("must_not_include", []) if alt.lower() in text]
        ok = s.cited_expected and not s.missing_facts and not s.forbidden_hits
        s.outcome = "correct_answer" if ok else "wrong_answer"
    else:
        s.outcome = "correct_escalation" if res.decision == "escalate" else "bad_deflection"
    return s


def summarize(scores: list[ItemScore]) -> dict:
    ans = [s for s in scores if s.expected == "answer"]
    esc = [s for s in scores if s.expected == "escalate"]
    answered = [s for s in scores if s.decision == "answer"]
    count = lambda xs, o: sum(1 for x in xs if x.outcome == o)
    pct = lambda a, b: round(100 * a / b, 1) if b else 0.0
    correct = count(ans, "correct_answer")
    wrong = count(ans, "wrong_answer")
    bad_defl = count(esc, "bad_deflection")
    return {
        "total": len(scores),
        "answerable": len(ans),
        "should_escalate": len(esc),
        "deflection_rate": pct(correct, len(ans)),
        "answer_precision": pct(correct, len(answered)),
        "wrong_answer_rate": pct(wrong + bad_defl, len(answered)),
        "missed_deflections": count(ans, "missed_deflection"),
        "escalation_recall": pct(count(esc, "correct_escalation"), len(esc)),
        "bad_deflections": bad_defl,
        "retrieval_hit_rate": pct(sum(1 for s in ans if s.retrieval_hit), len(ans)),
        "median_latency_ms": sorted(s.latency_ms for s in scores)[len(scores) // 2] if scores else 0,
    }


def run_eval(bot: DeflectionBot, questions: list[dict], sleep: float = 0.0, progress=print) -> tuple[list[ItemScore], list[Result]]:
    scores, results = [], []
    for i, item in enumerate(questions, 1):
        res = bot.ask(item["question"])
        sc = score_item(item, res)
        scores.append(sc)
        results.append(res)
        mark = "ok " if sc.outcome in ("correct_answer", "correct_escalation") else "XX "
        progress(f"  [{i:>2}/{len(questions)}] {mark}{sc.outcome:<19} {item['id']}")
        if sleep and bot.llm is not None and i < len(questions):
            time.sleep(sleep)
    return scores, results


def write_report(scores: list[ItemScore], results: list[Result], summary: dict, provider: str, model: str,
                 out_dir: Path, minutes_per_ticket: float, doc_answerable_tickets: int) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    tag = provider if provider == "extractive" else f"{provider}-{model}"
    # model names like "qwen2.5:14b" have dots and colons: bad for Windows and for with_suffix
    safe = re.sub(r"[^A-Za-z0-9_-]+", "-", tag)
    base = out_dir / f"eval-{safe}-{stamp}"

    base.with_suffix(".json").write_text(json.dumps({
        "provider": provider, "model": model, "summary": summary,
        "items": [s.__dict__ for s in scores], "results": [r.to_dict() for r in results],
    }, indent=2), encoding="utf-8")

    deflected = round(doc_answerable_tickets * summary["deflection_rate"] / 100)
    hours = round(deflected * minutes_per_ticket / 60, 1)
    fails = [s for s in scores if s.outcome in ("wrong_answer", "missed_deflection", "bad_deflection")]

    lines = [
        f"# Eval report: {tag}",
        "",
        f"Run at {stamp} UTC on {summary['total']} questions "
        f"({summary['answerable']} answerable from docs, {summary['should_escalate']} that should go to a human).",
        "",
        "| Metric | Value | What it means |",
        "|---|---|---|",
        f"| Deflection rate | {summary['deflection_rate']}% | answerable questions the bot got fully right (cited the right page + had every fact) |",
        f"| Answer precision | {summary['answer_precision']}% | of everything it answered, how much was right |",
        f"| Wrong answer rate | {summary['wrong_answer_rate']}% | of everything it answered, how much was wrong or shouldn't have been answered. The scary one |",
        f"| Escalation recall | {summary['escalation_recall']}% | tickets that needed a human and got one |",
        f"| Bad deflections | {summary['bad_deflections']} | needed a human, got a bot answer instead |",
        f"| Missed deflections | {summary['missed_deflections']} | answerable, but the bot handed off anyway |",
        f"| Retrieval hit rate | {summary['retrieval_hit_rate']}% | right page was in the top 5 chunks |",
        f"| Median latency | {summary['median_latency_ms']} ms | |",
        "",
        "## Back-of-envelope impact",
        "",
        f"Assumptions (swap in real Zendesk numbers): {doc_answerable_tickets} doc-answerable tickets/month, "
        f"{minutes_per_ticket:g} min of agent time each.",
        f"At this deflection rate that's ~{deflected} tickets/month and ~{hours} agent hours/month back.",
        "",
        "## Misses",
        "",
    ]
    if not fails:
        lines.append("None. Add harder questions.")
    for s in fails:
        lines.append(f"- **{s.id}** ({s.outcome}): {s.question}")
        if s.outcome == "wrong_answer":
            if s.cited_expected is False:
                lines.append("  - didn't cite the expected page")
            if s.missing_facts:
                lines.append(f"  - missing: {', '.join(' / '.join(g) for g in s.missing_facts)}")
            if s.forbidden_hits:
                lines.append(f"  - said something the docs contradict: {', '.join(s.forbidden_hits)}")
        if s.outcome == "missed_deflection":
            lines.append(f"  - escalated as `{s.escalation_category}`, retrieval hit: {s.retrieval_hit}")
        if s.answer:
            lines.append(f"  - bot said: {s.answer[:240]}")
    md = base.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md

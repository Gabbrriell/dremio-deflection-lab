"""The deflection bot: rules first, then retrieval, then a grounded answer or a handoff.

Pipeline for every question:
  1. Hard rules (outage, billing, security...). Hit = escalate, no LLM call.
  2. BM25 retrieval. If the docs barely cover the question = escalate.
  3. Answer from the retrieved chunks only (LLM, or the no-LLM extractive baseline).
  4. Guards: the answer must cite chunks it was actually given, and be confident enough.
     Fail a guard = escalate.

An escalation isn't a dead end. It comes with a handoff packet (category, priority,
which team, what docs were already checked) so the human starts warm.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from . import rules
from .index import BM25Index, Hit
from .text import split_sentences, tokenize

SYSTEM_PROMPT = """You are the first-line support assistant for Dremio, a data lakehouse platform.

Rules:
- Answer ONLY from the documentation excerpts provided. Never use outside knowledge.
- If the excerpts don't clearly answer the question, choose "escalate". A wrong answer costs
  more than a handoff.
- Also escalate if the question needs access to the customer's account or data, a commercial
  decision, or looks like a bug or an outage.
- A clear "no" from the docs IS an answer. If the docs say something isn't possible, isn't
  supported, or is only shown once, answer with that. Don't escalate just because the answer is no.
- If the docs state a requirement or limit the customer's setup breaks (wrong region, unsupported
  format, missing option), answer by stating the requirement and what to change.
- Keep answers short: 1 to 4 sentences. Use the exact option names, commands, defaults and
  limits from the docs. No filler, no "great question".
- Cite the excerpt labels you used (like "C2"). Every answer needs at least one citation.

Return only JSON:
{"decision": "answer" | "escalate",
 "answer": "string, empty if escalating",
 "citations": ["C1"],
 "confidence": 0.0 to 1.0,
 "escalation_reason": "string, empty if answering"}"""

FIRST_REPLIES = {
    "outage": "Thanks for flagging this, I've paged our on-call support engineer now. Can you share your project ID and roughly when the failures started?",
    "security": "Thanks for reporting this. I've routed it to our security team as a priority. Please don't share any credentials in this thread.",
    "billing": "Thanks, I've passed this to our billing team, they'll follow up with you directly.",
    "commercial": "Good question for your account team, I've looped them in and they'll reach out.",
    "account_action": "I've routed this to a support engineer who can verify your identity and take care of it.",
    "bug": "Thanks for the detail. I've escalated to a support engineer. A query profile and the Dremio version you're on will speed things up.",
    "account_specific": "A support engineer will look at this in your project directly. They'll reply here.",
    "needs_more_info": "Sorry you're stuck! Can you share what you were trying to do, the exact error message, and whether you're on Dremio Cloud or self-managed?",
    "no_docs_coverage":"I couldn't find this in our docs, so I've passed it to a support engineer.",
    "low_confidence": "I want to get this right, so I've passed it to a support engineer.",
    "ungrounded": "I want to get this right, so I've passed it to a support engineer.",
    "model_escalated": "I've passed this to a support engineer who can dig in properly.",
    "llm_error": "I've passed this to a support engineer.",
}


@dataclass
class Result:
    question: str
    decision: str  # "answer" or "escalate"
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    confidence: float = 0.0
    escalation: dict | None = None
    retrieved: list[dict] = field(default_factory=list)
    provider: str = ""
    latency_ms: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def cited_urls(self) -> list[str]:
        return [c["url"] for c in self.citations]


def _cite(hit: Hit) -> dict:
    return {"id": hit.chunk.id, "url": hit.chunk.url, "title": hit.chunk.title, "section": hit.chunk.section}


class DeflectionBot:
    def __init__(self, index: BM25Index, provider: str = "extractive", model: str | None = None,
                 k: int = 5, min_coverage: float = 0.2, min_confidence: float = 0.5):
        self.index = index
        self.provider = provider
        self.k = k
        self.min_coverage = min_coverage
        self.min_confidence = min_confidence
        self.llm = None
        if provider != "extractive":
            from .llm import LLM
            self.llm = LLM(provider, model)

    # ---- escalation helper -------------------------------------------------
    def _escalate(self, res: Result, category: str, reason: str, hits: list[Hit],
                  priority: str = "P3", route_to: str = "Support") -> Result:
        res.decision = "escalate"
        res.answer = ""
        res.citations = []
        res.escalation = {
            "category": category,
            "priority": priority,
            "route_to": route_to,
            "reason": reason,
            "docs_checked": list(dict.fromkeys(h.chunk.url for h in hits[:3])),
            "suggested_first_reply": FIRST_REPLIES.get(category, FIRST_REPLIES["model_escalated"]),
        }
        return res

    # ---- main entry --------------------------------------------------------
    def ask(self, question: str) -> Result:
        t0 = time.perf_counter()
        res = Result(question=question, decision="answer", provider=self.provider)
        try:
            return self._ask(question, res)
        finally:
            res.latency_ms = int((time.perf_counter() - t0) * 1000)

    def _ask(self, question: str, res: Result) -> Result:
        hit = rules.check(question)
        if hit:
            return self._escalate(res, hit.category, f"rule matched: '{hit.matched}'", [],
                                  hit.priority, hit.route_to)

        if len(set(tokenize(question))) < 3:
            # "it's not working" - nothing to search on, a human should ask what's up
            return self._escalate(res, "needs_more_info", "question too vague to search the docs", [])

        hits = self.index.search(question, k=self.k)
        res.retrieved = [{**_cite(h), "score": round(h.score, 2), "coverage": round(h.coverage, 2)} for h in hits]
        best_cov = max((h.coverage for h in hits), default=0.0)
        if not hits or best_cov < self.min_coverage:
            return self._escalate(res, "no_docs_coverage",
                                  f"best chunk covers {best_cov:.0%} of the question's terms", hits)

        if self.llm is None:
            self._extractive(question, hits, res)
        else:
            try:
                self._generate(question, hits, res)
            except Exception as exc:  # network, bad JSON, rate limit...
                return self._escalate(res, "llm_error", str(exc)[:200], hits)

        if res.decision == "escalate":
            return self._escalate(res, "model_escalated", res.escalation["reason"] if res.escalation else "", hits)
        if not res.citations:
            return self._escalate(res, "ungrounded", "answer had no valid citation", hits)
        if res.confidence < self.min_confidence:
            return self._escalate(res, "low_confidence", f"confidence {res.confidence:.2f}", hits)
        return res

    # ---- answer generators -------------------------------------------------
    def _generate(self, question: str, hits: list[Hit], res: Result) -> None:
        labels = {f"C{i + 1}": h for i, h in enumerate(hits)}
        context = "\n\n".join(
            f"[{lab}] {h.chunk.title} > {h.chunk.section}\nSource: {h.chunk.url}\n{h.chunk.text}"
            for lab, h in labels.items()
        )
        out = self.llm.complete_json(SYSTEM_PROMPT, f"Documentation excerpts:\n\n{context}\n\nCustomer question: {question}")
        decision = str(out.get("decision", "escalate")).lower()
        try:
            res.confidence = float(out.get("confidence", 0))
        except (TypeError, ValueError):
            res.confidence = 0.0
        if decision != "answer":
            res.decision = "escalate"
            res.escalation = {"reason": str(out.get("escalation_reason", ""))[:300]}
            return
        res.answer = str(out.get("answer", "")).strip()
        # grounding guard: drop any citation label we never handed the model
        seen = set()
        for lab in out.get("citations", []) or []:
            h = labels.get(str(lab).strip("[] "))
            if h and h.chunk.id not in seen:
                seen.add(h.chunk.id)
                res.citations.append(_cite(h))

    def _extractive(self, question: str, hits: list[Hit], res: Result) -> None:
        """No-LLM baseline: return the 2 sentences that best match the question."""
        q_terms = set(tokenize(question))
        idf = self.index.idf
        candidates = []
        for rank, h in enumerate(hits[:3]):
            for sent in split_sentences(h.chunk.text):
                terms = set(tokenize(sent))
                score = sum(idf.get(t, 0) for t in q_terms & terms) - 0.3 * rank
                if score > 0 and len(sent) > 20:
                    candidates.append((score, sent, h))
        candidates.sort(key=lambda x: x[0], reverse=True)
        picked = candidates[:1]
        for cand in candidates[1:]:
            # a second sentence only if it's from the same chunk or nearly as relevant
            if cand[2] is picked[0][2] or cand[0] >= 0.75 * picked[0][0]:
                picked.append(cand)
                break
        if not picked:
            res.decision = "escalate"
            res.escalation = {"reason": "no sentence matched the question"}
            return
        # lead with the section name, it often carries the actual option name
        # ("REMOVE ORPHAN FILES") that the sentence itself leaves out
        section = picked[0][2].chunk.section.split(" > ")[-1]
        res.answer = f"{section}: " + " ".join(s for _, s, _ in picked)
        ids = []
        for _, _, h in picked:
            if h.chunk.id not in ids:
                ids.append(h.chunk.id)
                res.citations.append(_cite(h))
        res.confidence = round(max(h.coverage for h in hits), 2)

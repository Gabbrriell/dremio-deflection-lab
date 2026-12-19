"""Hard escalation rules that run before the LLM sees anything.

Some tickets should never get a docs answer, no matter how good the docs are:
an outage, a billing problem, a possible breach. Catching those with plain rules is
cheap, predictable, and easy to explain to a support lead.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Rule:
    category: str
    priority: str
    route_to: str
    patterns: list[str]


RULES = [
    Rule("outage", "P1", "Support (on-call)", [
        r"\b(is|are|went|been|has been|have been) down\b", r"\boutage\b", r"\bsev ?1\b",
        r"\b(every|all) (of our )?quer(y|ies) (are |is )?fail", r"\bproduction\b.*\b(down|broken|failing)\b",
        r"\bnothing (is )?working\b",
    ]),
    Rule("security", "P1", "Security", [
        r"\bbreach", r"\bunauthori[sz]ed\b", r"\bcompromised?\b", r"\bleaked?\b", r"\bhacked\b",
        r"\bsomeone (else )?(accessed|logged in)\b",
    ]),
    Rule("billing", "P2", "Billing", [
        r"\binvoice", r"\bcharged\b", r"\brefund", r"\bbilling\b", r"\bpayment (failed|declined)\b",
        r"\bcredit card\b",
    ]),
    Rule("commercial", "P3", "Account team", [
        r"\bpric(e|ing)\b", r"\bdiscount", r"\bquote\b", r"\brenewal\b", r"\bcontract\b",
        r"\blicen[cs]e (cost|price|renewal|extension|key)\b", r"\bextend (our|my) licen[cs]e\b",
    ]),
    Rule("account_action", "P2", "Support", [
        r"\bdelete (my|our) (user |org |organization )?account\b", r"\bclose (my|our) account\b",
        r"\bdelete all (of )?(my|our) data\b", r"\bchange (the )?(org|organization) owner\b",
    ]),
    Rule("bug", "P2", "Support (engineering escalation)", [
        r"\bbug\b", r"\bregression\b", r"\bwrong results?\b", r"\bincorrect results?\b",
        r"\bafter (the |we )?upgrad", r"\bcrash(es|ed|ing)?\b",
    ]),
    Rule("account_specific", "P3", "Support", [
        # job IDs / query IDs / UUIDs pasted into the question
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        r"\b[0-9a-f]{16,}\b",
        r"\b(check|look at|investigate|look into) (our|my) (project|cluster|job|query|org)",
    ]),
]


@dataclass
class RuleHit:
    category: str
    priority: str
    route_to: str
    matched: str


def check(question: str) -> RuleHit | None:
    q = question.lower()
    for rule in RULES:
        for pat in rule.patterns:
            m = re.search(pat, q)
            if m:
                return RuleHit(rule.category, rule.priority, rule.route_to, m.group(0))
    return None

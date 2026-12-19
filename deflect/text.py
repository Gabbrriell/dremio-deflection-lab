"""Tiny text helpers: tokenizing, stopwords, a very light stemmer.

Kept dependency-free on purpose so the whole thing runs with no model downloads.
"""
from __future__ import annotations

import re

STOPWORDS = set(
    """
    a an and are as at be by can could do does did for from has have how i if in into is it its
    me my of on or our please should so that the their them then there these this to us was we
    what when where which who why will with would you your yours i'm im it's dont don't can't cant
    get got use using want need just also any some about way there's here
    but than they because still actually always again before one make keep says see tell look
    put let won isn couldn wasn doesn didn aren help asap someone now think like part give whats
    """.split()
)

# Support-speak -> docs-speak. Customers say "PAT", docs say "personal access token".
SYNONYMS = {
    "pat": "personal access token", "pats": "personal access token",
    "auth": "authentication", "creds": "credentials", "agg": "aggregation",
    "sso": "sso single sign-on", "m1": "apple silicon", "m2": "apple silicon", "m3": "apple silicon",
    "m4": "apple silicon", "timeout": "timeout time limit", "perms": "privileges",
    "permissions": "permissions privileges",
}

_TOKEN_RE = re.compile(r"[a-z0-9_]+(?:[.\-][a-z0-9_]+)*")


def _stem(word: str) -> str:
    # Deliberately simple. Good enough to match "reflections" with "reflection",
    # "snapshots" with "snapshot", "expired" with "expire".
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ied", "es", "ed", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            if suffix in ("ies", "ied"):
                return word[: -len(suffix)] + "y"
            return word[: -len(suffix)]
    return word


def expand_query(text: str) -> str:
    words = text.lower().split()
    extra = [SYNONYMS[w.strip("?,.!()")] for w in words if w.strip("?,.!()") in SYNONYMS]
    return text + (" " + " ".join(extra) if extra else "")


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    tokens = _TOKEN_RE.findall(text.lower())
    out = []
    for tok in tokens:
        if len(tok) < 2 or (not keep_stopwords and tok in STOPWORDS):
            continue
        out.append(_stem(tok))
    return out


def split_sentences(text: str) -> list[str]:
    # Markdown-aware enough: break on sentence punctuation and on list/table lines.
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("```"):
            continue
        lines.append(line)
    sentences: list[str] = []
    for line in lines:
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z`*(])", line)
        sentences.extend(p.strip() for p in parts if p.strip())
    return sentences

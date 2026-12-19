"""Plain BM25 over doc chunks. No embeddings, no vector DB, runs anywhere.

Why BM25 and not embeddings: support questions are full of exact terms (ON_ERROR,
32010, VACUUM, PAT). Lexical search nails those, it's free, and it's easy to debug
when retrieval misses. Swapping in embeddings later is one class.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .chunk import Chunk
from .text import expand_query, tokenize


@dataclass
class Hit:
    chunk: Chunk
    score: float
    coverage: float  # IDF-weighted share of the question's terms found in this chunk


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        # heading + title words count double, they're strong signals in docs
        self.tokens = [
            tokenize(f"{c.title} {c.section} {c.section}") + tokenize(c.text) for c in chunks
        ]
        self.tf = [Counter(t) for t in self.tokens]
        self.lengths = [len(t) for t in self.tokens]
        self.avgdl = (sum(self.lengths) / len(self.lengths)) if chunks else 0.0
        df: Counter = Counter()
        for t in self.tokens:
            df.update(set(t))
        n = len(chunks)
        self.idf = {term: math.log(1 + (n - d + 0.5) / (d + 0.5)) for term, d in df.items()}

    def search(self, query: str, k: int = 5) -> list[Hit]:
        q_terms = tokenize(expand_query(query))
        if not q_terms or not self.chunks:
            return []
        unique_q = set(q_terms)
        # terms the corpus has never seen get the max IDF, so "iphone" or "salesforce"
        # drag coverage down hard. That's the point: they signal "not in our docs".
        unseen = math.log(1 + (len(self.chunks) + 0.5) / 0.5)
        weight = {t: self.idf.get(t, unseen) for t in unique_q}
        total_w = sum(weight.values())
        scored = []
        for i, tf in enumerate(self.tf):
            score = 0.0
            for term in q_terms:
                f = tf.get(term)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avgdl)
                score += self.idf[term] * f * (self.k1 + 1) / denom
            if score > 0:
                cov = sum(weight[t] for t in unique_q & tf.keys()) / total_w
                scored.append((score, cov, i))
        scored.sort(reverse=True)
        return [Hit(self.chunks[i], s, c) for s, c, i in scored[:k]]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([c.to_dict() for c in self.chunks]), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "BM25Index":
        if not path.exists():
            raise FileNotFoundError(
                f"No index at {path}. Run `py -m deflect fetch` then `py -m deflect index` first."
            )
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls([Chunk(**d) for d in data])

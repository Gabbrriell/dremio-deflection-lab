"""Split the fetched markdown docs into heading-aware chunks."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")


@dataclass
class Chunk:
    id: str
    url: str
    title: str
    section: str
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


def read_doc(path: Path) -> tuple[dict, str]:
    raw = path.read_text(encoding="utf-8")
    if raw.startswith("---"):
        _, front, body = raw.split("---", 2)
        return yaml.safe_load(front) or {}, body.strip()
    return {}, raw


def _windows(words: list[str], size: int, overlap: int) -> list[list[str]]:
    if len(words) <= size:
        return [words]
    out, start = [], 0
    while start < len(words):
        out.append(words[start : start + size])
        if start + size >= len(words):
            break
        start += size - overlap
    return out


def chunk_doc(meta: dict, body: str, doc_id: str, max_words: int = 220, overlap: int = 40) -> list[Chunk]:
    title = meta.get("title", doc_id)
    url = meta.get("url", "")
    sections: list[tuple[str, list[str]]] = []
    trail: list[str] = []
    current: list[str] = []

    def flush():
        if any(l.strip() for l in current):
            sections.append((" > ".join(trail) or title, current.copy()))
        current.clear()

    for line in body.splitlines():
        m = HEADING_RE.match(line)
        if m:
            flush()
            level = len(m.group(1))
            trail[:] = trail[: max(level - 1, 0)]
            trail.append(m.group(2).strip())
            continue
        current.append(line)
    flush()

    chunks: list[Chunk] = []
    for section, lines in sections:
        words = "\n".join(lines).split(" ")
        for win in _windows(words, max_words, overlap):
            text = " ".join(win).strip()
            if len(text) < 40:
                continue
            chunks.append(Chunk(f"{doc_id}#{len(chunks)}", url, title, section, text))
    return chunks


def chunk_dir(docs_dir: Path, **kw) -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for path in sorted(docs_dir.glob("*.md")):
        meta, body = read_doc(path)
        all_chunks.extend(chunk_doc(meta, body, path.stem, **kw))
    return all_chunks

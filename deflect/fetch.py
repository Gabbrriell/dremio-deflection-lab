"""Pull the doc pages listed in config/sources.yaml and save them as markdown.

The docs are not committed to the repo (they're Dremio's content). You fetch them
locally, the bot indexes them, done.
"""
from __future__ import annotations

import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
import yaml
from bs4 import BeautifulSoup
from markdownify import markdownify

USER_AGENT = "dremio-deflection-lab/0.1 (portfolio project; github.com/Gabbrriell)"

# Docusaurus chrome we don't want in the corpus
DROP_SELECTORS = [
    "nav", "footer", "button", "svg", "script", "style",
    ".theme-doc-toc-mobile", ".theme-doc-breadcrumbs", ".theme-doc-footer",
    ".pagination-nav", ".hash-link", ".theme-edit-this-page", ".table-of-contents",
]


def slug_for(url: str) -> str:
    path = urlparse(url).path.strip("/")
    return (path.replace("/", "__") or "index")[:180]


def html_to_markdown(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("h1") or soup.find("title")
    title = title_tag.get_text(" ", strip=True) if title_tag else ""

    root = (
        soup.select_one("article .theme-doc-markdown")
        or soup.select_one("article .markdown")
        or soup.select_one("article")
        or soup.select_one("main")
        or soup.body
        or soup
    )
    for sel in DROP_SELECTORS:
        for el in root.select(sel):
            el.decompose()

    md = markdownify(str(root), heading_style="ATX", bullets="-", strip=["a", "img"])
    # collapse runs of blank lines
    lines, blank = [], 0
    for line in md.splitlines():
        if line.strip():
            blank = 0
            lines.append(line.rstrip())
        else:
            blank += 1
            if blank == 1:
                lines.append("")
    return title, "\n".join(lines).strip()


def _robots_ok(url: str, cache: dict) -> bool:
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    if base not in cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            resp = requests.get(base + "/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=15)
            rp.parse(resp.text.splitlines() if resp.ok else [])
        except requests.RequestException:
            rp.parse([])
        cache[base] = rp
    return cache[base].can_fetch(USER_AGENT, url)


def load_sources(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data["pages"]


def fetch_all(sources_path: Path, out_dir: Path, delay: float = 1.0, force: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = load_sources(sources_path)
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    robots: dict = {}
    stats = {"fetched": 0, "skipped_cached": 0, "failed": [], "blocked_by_robots": []}

    for page in pages:
        url = page["url"]
        target = out_dir / f"{slug_for(url)}.md"
        if target.exists() and not force:
            stats["skipped_cached"] += 1
            continue
        if not _robots_ok(url, robots):
            stats["blocked_by_robots"].append(url)
            continue
        try:
            resp = None
            for attempt in range(3):
                resp = session.get(url, timeout=30)
                if resp.status_code in (429, 500, 502, 503, 504):
                    time.sleep(2 ** attempt * 2)
                    continue
                break
            resp.raise_for_status()
        except requests.RequestException as exc:
            stats["failed"].append(f"{url} ({exc})")
            continue

        title, body = html_to_markdown(resp.text)
        if len(body) < 200:
            stats["failed"].append(f"{url} (page came back nearly empty, maybe moved?)")
            continue
        front = {
            "url": url,
            "title": title or page.get("title", ""),
            "product": page.get("product", ""),
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        target.write_text("---\n" + yaml.safe_dump(front, sort_keys=False) + "---\n\n" + body + "\n", encoding="utf-8")
        stats["fetched"] += 1
        time.sleep(delay)
    return stats

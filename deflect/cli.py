"""Command line: fetch, index, ask, eval, mcp."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "data" / "docs"
INDEX_PATH = ROOT / "data" / "index.json"
SOURCES = ROOT / "config" / "sources.yaml"
QUESTIONS = ROOT / "evals" / "questions.yaml"
REPORTS = ROOT / "reports"


def load_env(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader so we don't need python-dotenv."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def default_provider() -> str:
    if os.getenv("DEFLECT_PROVIDER"):
        return os.environ["DEFLECT_PROVIDER"]
    for prov, env in (("gemini", "GEMINI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"), ("openai", "OPENAI_API_KEY")):
        if os.getenv(env):
            return prov
    return "extractive"


def make_bot(provider: str, model: str | None):
    from .bot import DeflectionBot
    from .index import BM25Index
    return DeflectionBot(BM25Index.load(INDEX_PATH), provider=provider, model=model)


def cmd_fetch(args) -> int:
    from .fetch import fetch_all
    print(f"Fetching pages from {SOURCES.relative_to(ROOT)} ...")
    stats = fetch_all(SOURCES, DOCS_DIR, delay=args.delay, force=args.force)
    print(f"fetched {stats['fetched']}, already cached {stats['skipped_cached']}")
    for f in stats["failed"]:
        print(f"  failed: {f}")
    for b in stats["blocked_by_robots"]:
        print(f"  skipped (robots.txt): {b}")
    return 0 if not stats["failed"] else 1


def cmd_index(args) -> int:
    from .chunk import chunk_dir
    from .index import BM25Index
    if not any(DOCS_DIR.glob("*.md")):
        print("No docs yet. Run `py -m deflect fetch` first.")
        return 1
    chunks = chunk_dir(DOCS_DIR)
    BM25Index(chunks).save(INDEX_PATH)
    pages = len({c.url for c in chunks})
    print(f"indexed {len(chunks)} chunks from {pages} pages -> {INDEX_PATH.relative_to(ROOT)}")
    return 0


def cmd_ask(args) -> int:
    bot = make_bot(args.provider, args.model)
    res = bot.ask(args.question)
    if args.json:
        print(json.dumps(res.to_dict(), indent=2))
        return 0
    print()
    if res.decision == "answer":
        print(res.answer)
        print()
        for c in res.citations:
            print(f"  source: {c['title']} > {c['section']}\n          {c['url']}")
        print(f"\n  [{res.provider}, confidence {res.confidence:.2f}, {res.latency_ms} ms]")
    else:
        e = res.escalation
        print(f"ESCALATE -> {e['route_to']} ({e['priority']}, {e['category']})")
        print(f"  why: {e['reason']}")
        if e["docs_checked"]:
            print("  docs already checked:")
            for u in e["docs_checked"]:
                print(f"    {u}")
        print(f"  suggested first reply: {e['suggested_first_reply']}")
    return 0


def cmd_eval(args) -> int:
    from .evaluate import load_questions, run_eval, summarize, write_report
    bot = make_bot(args.provider, args.model)
    qs = load_questions(Path(args.questions))
    if args.only:
        wanted = set(args.only.split(","))
        qs = [q for q in qs if q["id"] in wanted]
    model = bot.llm.model if bot.llm else "none"
    if args.sleep is None:
        local = args.provider in ("extractive", "ollama")
        args.sleep = float(os.getenv("DEFLECT_EVAL_SLEEP", "0" if local else "4"))
    print(f"Running {len(qs)} questions with provider={args.provider} model={model}")
    scores, results = run_eval(bot, qs, sleep=args.sleep)
    summary = summarize(scores)
    report = write_report(scores, results, summary, args.provider, model, REPORTS,
                          args.minutes_per_ticket, args.tickets)
    print()
    for key in ("deflection_rate", "answer_precision", "wrong_answer_rate", "escalation_recall", "retrieval_hit_rate"):
        print(f"  {key:<20} {summary[key]}%")
    print(f"  {'bad_deflections':<20} {summary['bad_deflections']}")
    print(f"\nreport: {report.relative_to(ROOT)}")
    return 0


def cmd_mcp(args) -> int:
    from .mcp_server import serve
    serve(INDEX_PATH, args.provider, args.model)
    return 0


def main(argv: list[str] | None = None) -> int:
    load_env()
    p = argparse.ArgumentParser(prog="deflect", description="Docs-grounded support deflection bot + evals")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="download the doc pages in config/sources.yaml")
    f.add_argument("--force", action="store_true", help="re-download pages already cached")
    f.add_argument("--delay", type=float, default=1.0, help="seconds between requests (be polite)")
    f.set_defaults(func=cmd_fetch)

    i = sub.add_parser("index", help="chunk the docs and build the BM25 index")
    i.set_defaults(func=cmd_index)

    for name, helptext in (("ask", "ask one question"), ("eval", "run the eval set"), ("mcp", "run as an MCP server")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--provider", default=default_provider(),
                        choices=["extractive", "ollama", "gemini", "anthropic", "openai"])
        sp.add_argument("--model", default=None, help="override the provider's default model")
        if name == "ask":
            sp.add_argument("question")
            sp.add_argument("--json", action="store_true", help="print the full result as JSON")
            sp.set_defaults(func=cmd_ask)
        elif name == "eval":
            sp.add_argument("--questions", default=str(QUESTIONS))
            sp.add_argument("--only", default="", help="comma-separated question ids")
            sp.add_argument("--sleep", type=float, default=None,
                            help="seconds between LLM calls (default 0 for ollama/extractive, 4 for cloud APIs)")
            sp.add_argument("--minutes-per-ticket", type=float, default=20.0)
            sp.add_argument("--tickets", type=int, default=300, help="doc-answerable tickets per month (assumption)")
            sp.set_defaults(func=cmd_eval)
        else:
            sp.set_defaults(func=cmd_mcp)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

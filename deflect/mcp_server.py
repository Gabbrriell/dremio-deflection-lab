"""Expose the bot as an MCP server, so any MCP client (Claude Desktop, Claude Code,
an internal agent) can search the docs or ask the bot as a tool.

Tools:
  search_docs(query, k)  raw BM25 hits, no LLM
  ask_support(question)  the full pipeline: answer with citations, or a handoff packet
"""
from __future__ import annotations

import json
from pathlib import Path


def build_server(index_path: Path, provider: str, model: str | None):
    try:  # mcp >= 2
        from mcp.server.mcpserver import MCPServer as Server
    except ImportError:  # mcp 1.x
        from mcp.server.fastmcp import FastMCP as Server

    from .bot import DeflectionBot
    from .index import BM25Index

    index = BM25Index.load(index_path)
    bot = DeflectionBot(index, provider=provider, model=model)
    server = Server("dremio-docs-deflection")

    @server.tool()
    def search_docs(query: str, k: int = 5) -> str:
        """Search the indexed Dremio docs. Returns the top matching chunks with their source URLs."""
        hits = index.search(query, k=max(1, min(k, 10)))
        return json.dumps([
            {"url": h.chunk.url, "title": h.chunk.title, "section": h.chunk.section,
             "score": round(h.score, 2), "text": h.chunk.text[:1200]}
            for h in hits
        ], indent=2)

    @server.tool()
    def ask_support(question: str) -> str:
        """Ask the support bot. Returns a docs-grounded answer with citations, or an escalation
        packet (category, priority, team, docs already checked) when a human should take it."""
        return json.dumps(bot.ask(question).to_dict(), indent=2)

    return server


def serve(index_path: Path, provider: str, model: str | None) -> None:
    build_server(index_path, provider, model).run("stdio")

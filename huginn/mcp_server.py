"""
Native MCP (Model Context Protocol) stdio server for Huginn.
Zero extra dependencies — implements JSON-RPC 2.0 MCP tools directly over stdin/stdout.

Usage in Claude Desktop / Cursor / Antigravity MCP config:
{
  "mcpServers": {
    "huginn": {
      "command": "python",
      "args": ["-m", "huginn.mcp_server"]
    }
  }
}
"""
from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from . import __version__
from .db import get_topic, init_db, list_repos, list_topics
from .digest_api import render_digest_markdown, serialize_digest_item
from .early_signals import get_early_signals
from .github_radar import scan_all_topics, scan_topic
from .summarizer import compare_repos_with_ai, summarize_repo
from .translator import translate_repos_batch

TOOLS: list[dict[str, Any]] = [
    {
        "name": "huginn_list_topics",
        "description": "List all configured GitHub trend topics in Huginn with repo counts.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "huginn_get_digest",
        "description": "Get a curated digest of fast-rising GitHub repositories by topic, lens (all/rising/hot/weekly), and optional fresh scan.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic slug (e.g. voice-ai, video-ai, local-llm, science)"},
                "lens": {"type": "string", "enum": ["all", "rising", "hot", "weekly"], "default": "all"},
                "limit": {"type": "integer", "default": 8, "minimum": 1, "maximum": 30},
                "scan": {"type": "boolean", "default": False, "description": "Run a fresh GitHub scan first"},
                "translate": {"type": "boolean", "default": False, "description": "Translate missing descriptions"},
                "summarize": {"type": "boolean", "default": False, "description": "Generate AI summaries via configured LLM"},
                "lang": {"type": "string", "default": "ru"},
            },
        },
    },
    {
        "name": "huginn_scan_topic",
        "description": "Trigger a fresh GitHub radar scan for one topic (or all topics if omitted).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Topic slug, or omit to scan all topics"},
            },
        },
    },
    {
        "name": "huginn_early_signals",
        "description": "Fetch early AI signals from Hugging Face Trending models and daily arXiv papers.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "huginn_compare_repos",
        "description": "Compare 2 to 4 Huginn repositories side by side using the configured LLM.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "minItems": 2,
                    "maxItems": 4,
                },
            },
            "required": ["repo_ids"],
        },
    },
]


async def _call_tool(name: str, args: dict[str, Any]) -> str:
    if name == "huginn_list_topics":
        topics = list_topics()
        return "\n".join(
            f"- `{t['slug']}` — {t['icon']} {t['name']} ({t['repo_count']} repos): {t['description']}"
            for t in topics
        )

    if name == "huginn_scan_topic":
        topic = args.get("topic")
        res = await (scan_topic(topic) if topic else scan_all_topics())
        return json.dumps(res, ensure_ascii=False, indent=2)

    if name == "huginn_early_signals":
        data = await get_early_signals()
        return json.dumps(data, ensure_ascii=False, indent=2)

    if name == "huginn_compare_repos":
        ids = [int(x) for x in (args.get("repo_ids") or [])]
        res = await compare_repos_with_ai(ids)
        return json.dumps(res, ensure_ascii=False, indent=2)

    if name == "huginn_get_digest":
        topic = args.get("topic") or None
        lens = args.get("lens") or "all"
        limit = int(args.get("limit") or 8)
        lang = args.get("lang") or "ru"
        if args.get("scan"):
            await (scan_topic(topic) if topic else scan_all_topics())

        repos = list_repos(topic_slug=topic, lens=lens, sort="momentum", limit=limit)
        if args.get("translate") and repos:
            await translate_repos_batch([r["id"] for r in repos], target_lang=lang)
            repos = list_repos(topic_slug=topic, lens=lens, sort="momentum", limit=limit)
        if args.get("summarize") and repos:
            for r in repos:
                if not r.get("summary"):
                    try:
                        await summarize_repo(r["id"])
                    except Exception:
                        break
            repos = list_repos(topic_slug=topic, lens=lens, sort="momentum", limit=limit)

        items = [serialize_digest_item(r, lang=lang) for r in repos]
        topic_obj = get_topic(topic) if topic else None
        title = f"Huginn — {topic_obj['name']}" if topic_obj else "Huginn — Дайджест GitHub"
        return render_digest_markdown(items, title=title)

    raise ValueError(f"Unknown tool: {name}")


def _write_msg(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


async def _handle_request(req: dict[str, Any]) -> None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return

    try:
        if method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "huginn", "version": __version__},
            }
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            text = await _call_tool(tool_name, tool_args)
            result = {"content": [{"type": "text", "text": text}]}
        elif method == "ping":
            result = {}
        else:
            if req_id is not None:
                _write_msg(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    }
                )
            return

        if req_id is not None:
            _write_msg({"jsonrpc": "2.0", "id": req_id, "result": result})
    except Exception as exc:
        if req_id is not None:
            _write_msg(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": str(exc) or type(exc).__name__},
                }
            )


async def _serve_stdio() -> None:
    init_db()
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        await _handle_request(req)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    asyncio.run(_serve_stdio())


if __name__ == "__main__":
    main()

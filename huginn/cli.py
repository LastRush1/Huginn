from __future__ import annotations

import argparse
import asyncio
import json
import sys

from .db import get_topic, init_db, list_repos, list_topics
from .digest_api import render_digest_markdown, serialize_digest_item
from .github_radar import scan_all_topics, scan_topic
from .summarizer import summarize_repo
from .translator import translate_repos_batch


async def _run(args: argparse.Namespace) -> int:
    init_db()

    if args.command == "topics":
        topics = list_topics()
        if args.format == "json":
            print(json.dumps(topics, ensure_ascii=False, indent=2))
        else:
            for t in topics:
                print(f"- {t['slug']}: {t['icon']} {t['name']} ({t['repo_count']})")
        return 0

    if args.command == "scan":
        res = await (scan_topic(args.topic) if args.topic else scan_all_topics())
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.command == "digest":
        if args.scan:
            if args.topic:
                await scan_topic(args.topic)
            else:
                await scan_all_topics()

        repos = list_repos(
            topic_slug=args.topic or None,
            lens=args.lens,
            sort=args.sort,
            limit=args.limit,
        )

        if args.translate and repos:
            await translate_repos_batch([r["id"] for r in repos], target_lang=args.lang)
            repos = list_repos(
                topic_slug=args.topic or None,
                lens=args.lens,
                sort=args.sort,
                limit=args.limit,
            )

        if args.summarize and repos:
            for r in repos:
                if not r.get("summary"):
                    try:
                        await summarize_repo(r["id"])
                    except Exception:
                        break
            repos = list_repos(
                topic_slug=args.topic or None,
                lens=args.lens,
                sort=args.sort,
                limit=args.limit,
            )

        items = [serialize_digest_item(r, lang=args.lang) for r in repos]
        if args.format == "json":
            print(json.dumps({"count": len(items), "items": items}, ensure_ascii=False, indent=2))
        else:
            topic_obj = get_topic(args.topic) if args.topic else None
            title = f"Huginn — {topic_obj['name']}" if topic_obj else "Huginn — Дайджест трендов GitHub"
            print(render_digest_markdown(items, title=title))
        return 0

    return 1


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(prog="python -m huginn.cli", description="Huginn CLI for AI agents")
    sub = parser.add_subparsers(dest="command", required=True)

    p_topics = sub.add_parser("topics", help="List available topics")
    p_topics.add_argument("--format", choices=["markdown", "json"], default="markdown")

    p_scan = sub.add_parser("scan", help="Scan GitHub for rising repos")
    p_scan.add_argument("--topic", default=None, help="Topic slug (omit to scan all)")

    p_digest = sub.add_parser("digest", help="Get structured digest")
    p_digest.add_argument("--topic", default=None, help="Topic slug")
    p_digest.add_argument("--lens", choices=["all", "rising", "hot"], default="all")
    p_digest.add_argument("--sort", choices=["momentum", "velocity", "delta", "newest", "stars"], default="momentum")
    p_digest.add_argument("--limit", type=int, default=10)
    p_digest.add_argument("--lang", default="ru")
    p_digest.add_argument("--scan", action="store_true", help="Scan GitHub before returning digest")
    p_digest.add_argument("--translate", action="store_true", help="Translate missing descriptions")
    p_digest.add_argument("--summarize", action="store_true", help="Generate AI summaries via configured LLM")
    p_digest.add_argument("--format", choices=["markdown", "json"], default="markdown")

    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()

from __future__ import annotations

import re
import time
from typing import Any

import httpx

GITHUB_URL_RE = re.compile(r"https?://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")

_CACHE: dict[str, tuple[float, Any]] = {}
CACHE_TTL_SEC = 1800  # 30 minutes


def _cache_get(key: str) -> Any | None:
    entry = _CACHE.get(key)
    if not entry:
        return None
    ts, val = entry
    if (time.time() - ts) > CACHE_TTL_SEC:
        return None
    return val


def _cache_set(key: str, val: Any) -> None:
    _CACHE[key] = (time.time(), val)


async def fetch_hf_daily_papers(limit: int = 12) -> list[dict[str, Any]]:
    cached = _cache_get("hf_papers")
    if cached is not None:
        return cached[:limit]

    items: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://huggingface.co/api/daily_papers",
            params={"limit": max(limit, 15)},
            headers={"User-Agent": "Huginn-Radar/0.1"},
        )
        if resp.status_code != 200:
            return []
        data = resp.json()

    for entry in data if isinstance(data, list) else []:
        paper = entry.get("paper") or {}
        pid = paper.get("id") or ""
        title = (entry.get("title") or paper.get("title") or "").strip()
        summary = (paper.get("summary") or entry.get("summary") or "").strip()
        github_url = (paper.get("githubRepo") or "").strip()
        if not github_url:
            m = GITHUB_URL_RE.search(summary)
            if m:
                github_url = m.group(0).rstrip(".,)")
        items.append(
            {
                "source": "arxiv",
                "id": pid,
                "title": title,
                "summary": summary[:420],
                "upvotes": int(paper.get("upvotes") or entry.get("numUpvotes") or 0),
                "url": f"https://huggingface.co/papers/{pid}" if pid else "",
                "arxiv_url": f"https://arxiv.org/abs/{pid}" if pid else "",
                "github_url": github_url,
                "github_stars": int(paper.get("githubStars") or 0),
                "thumbnail": entry.get("thumbnail") or "",
                "published_at": entry.get("publishedAt") or paper.get("publishedAt") or "",
            }
        )

    _cache_set("hf_papers", items)
    return items[:limit]


async def fetch_hf_trending_models(limit: int = 12) -> list[dict[str, Any]]:
    cached = _cache_get("hf_models")
    if cached is not None:
        return cached[:limit]

    items: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://huggingface.co/api/trending",
            params={"type": "model", "limit": max(limit, 15)},
            headers={"User-Agent": "Huginn-Radar/0.1"},
        )
        if resp.status_code != 200:
            return []
        data = resp.json()

    for entry in (data.get("recentlyTrending") or []) if isinstance(data, dict) else []:
        rd = entry.get("repoData") or {}
        repo_id = (rd.get("id") or "").strip()
        if not repo_id:
            continue
        items.append(
            {
                "source": "huggingface",
                "id": repo_id,
                "title": repo_id,
                "summary": f"Pipeline: {rd.get('pipeline_tag') or 'AI model'} | Downloads: {rd.get('downloads') or 0}",
                "pipeline_tag": rd.get("pipeline_tag") or "",
                "likes": int(rd.get("likes") or 0),
                "downloads": int(rd.get("downloads") or 0),
                "url": f"https://huggingface.co/{repo_id}",
                "published_at": rd.get("lastModified") or "",
            }
        )

    _cache_set("hf_models", items)
    return items[:limit]


async def get_early_signals(force: bool = False) -> dict[str, Any]:
    if force:
        _CACHE.clear()
    papers = await fetch_hf_daily_papers(12)
    models = await fetch_hf_trending_models(12)
    return {"papers": papers, "models": models}

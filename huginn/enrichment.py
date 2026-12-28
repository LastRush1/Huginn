from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote

import httpx

from .db import get_repo_by_id, save_enrichment
from .github_radar import GITHUB_API, _github_headers

MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
HTML_IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.IGNORECASE)

BADGE_PATTERNS = re.compile(
    r"(shields\.io|img\.shields|badgen\.net|badge\.fury|travis-ci|codecov\.io|"
    r"coveralls\.io|github\.com/[^/]+/[^/]+/workflows|github\.com/[^/]+/[^/]+/actions|"
    r"star-history\.com|api\.star-history|komarev\.com|visitor-badge|hits\.seeyoufarm|"
    r"buymeacoffee|ko-fi|patreon|discord\.com/api/guilds|opencollective|"
    r"pypi\.org/project|npmjs\.com/package|sonarcloud|snyk\.io|circleci|david-dm|"
    r"trendshift\.io/api/badge|awesome\.re|repostatus\.org|pepy\.tech|badges/)",
    re.IGNORECASE,
)


def _normalize_image_url(url: str, full_name: str, default_branch: str = "main") -> str:
    u = url.strip().strip("<>")
    if not u or u.startswith("data:"):
        return ""
    if u.startswith("//"):
        u = "https:" + u
    elif not u.startswith(("http://", "https://")):
        clean_path = u.lstrip("./").lstrip("/")
        u = f"https://raw.githubusercontent.com/{full_name}/{default_branch}/{clean_path}"
    else:
        # Convert github.com/owner/repo/blob/branch/path -> raw.githubusercontent.com
        m = re.match(
            r"https?://github\.com/([^/]+/[^/]+)/blob/([^/]+)/(.+)",
            u,
            flags=re.IGNORECASE,
        )
        if m:
            u = f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}"
        elif "github.com/" in u and "/raw/" in u:
            u = u.replace("github.com/", "raw.githubusercontent.com/").replace("/raw/", "/")
    return u


def extract_preview_image(
    readme_raw: str, full_name: str, default_branch: str = "main"
) -> str:
    """Extract the first meaningful screenshot/GIF/banner image from raw README."""
    if not readme_raw:
        return ""

    candidates: list[str] = []
    for match in MD_IMAGE_RE.finditer(readme_raw):
        candidates.append(match.group(1))
    for match in HTML_IMG_RE.finditer(readme_raw):
        candidates.append(match.group(1))

    # Prefer GIF / PNG / JPG / WEBP over SVG (SVGs in READMEs are usually badges/logos)
    svg_fallback = ""
    for raw_url in candidates:
        if BADGE_PATTERNS.search(raw_url):
            continue
        url = _normalize_image_url(raw_url, full_name, default_branch)
        if not url or BADGE_PATTERNS.search(url):
            continue
        lower = url.lower().split("?")[0]
        if lower.endswith(".svg"):
            if not svg_fallback and "logo" not in lower and "icon" not in lower:
                svg_fallback = url
            continue
        if any(lower.endswith(ext) for ext in (".gif", ".png", ".jpg", ".jpeg", ".webp")):
            return url
        if "user-images.githubusercontent.com" in lower or "github.com/user-attachments/assets" in lower:
            return url

    return svg_fallback


async def fetch_raw_readme_unstripped(
    client: httpx.AsyncClient, full_name: str
) -> str:
    headers = _github_headers()
    headers["Accept"] = "application/vnd.github.raw+json"
    resp = await client.get(f"{GITHUB_API}/repos/{full_name}/readme", headers=headers)
    if resp.status_code != 200:
        return ""
    return resp.text[:40000]


async def fetch_latest_release(client: httpx.AsyncClient, full_name: str) -> str:
    resp = await client.get(
        f"{GITHUB_API}/repos/{full_name}/releases/latest",
        headers=_github_headers(),
    )
    if resp.status_code != 200:
        return ""
    data = resp.json()
    tag = (data.get("tag_name") or data.get("name") or "").strip()
    return tag[:40]


async def fetch_hn_signal(client: httpx.AsyncClient, full_name: str) -> tuple[int, str]:
    """Query free Algolia Hacker News API for discussions mentioning this repository."""
    query = quote(f"github.com/{full_name}")
    resp = await client.get(
        f"https://hn.algolia.com/api/v1/search?query={query}&tags=story&hitsPerPage=3",
        headers={"User-Agent": "Huginn-Radar/0.1"},
    )
    if resp.status_code != 200:
        return 0, ""
    hits = resp.json().get("hits") or []
    best_points = 0
    best_url = ""
    needle = full_name.lower()
    for hit in hits:
        url = (hit.get("url") or "").lower()
        title = (hit.get("title") or "").lower()
        if needle in url or needle.split("/")[-1] in title:
            pts = int(hit.get("points") or 0)
            if pts > best_points:
                best_points = pts
                oid = hit.get("objectID") or ""
                best_url = f"https://news.ycombinator.com/item?id={oid}" if oid else ""
    return best_points, best_url


async def enrich_repo(repo_id: int, force: bool = False) -> dict[str, Any]:
    repo = get_repo_by_id(repo_id)
    if not repo:
        raise ValueError(f"Репозиторий #{repo_id} не найден")

    if repo.get("enriched_at") and not force:
        return repo

    full_name = repo["full_name"]
    default_branch = repo.get("default_branch") or "main"

    async with httpx.AsyncClient(timeout=15.0) as client:
        readme_task = fetch_raw_readme_unstripped(client, full_name)
        release_task = fetch_latest_release(client, full_name)
        hn_task = fetch_hn_signal(client, full_name)

        readme_raw, latest_release, hn_res = await asyncio.gather(
            readme_task, release_task, hn_task, return_exceptions=True
        )

    preview = ""
    if isinstance(readme_raw, str) and readme_raw:
        preview = extract_preview_image(readme_raw, full_name, default_branch)

    release_tag = latest_release if isinstance(latest_release, str) else ""
    hn_points, hn_url = (0, "")
    if isinstance(hn_res, tuple):
        hn_points, hn_url = hn_res

    save_enrichment(
        repo_id,
        preview_image=preview,
        latest_release=release_tag,
        hn_points=hn_points,
        hn_url=hn_url,
    )
    updated = get_repo_by_id(repo_id)
    assert updated is not None
    return updated


async def enrich_repos_batch(repo_ids: list[int], limit: int = 12) -> dict[str, Any]:
    sem = asyncio.Semaphore(4)
    enriched = 0
    errors: list[str] = []

    async def _one(rid: int) -> None:
        nonlocal enriched
        async with sem:
            try:
                await enrich_repo(rid, force=False)
                enriched += 1
            except Exception as exc:
                errors.append(f"#{rid}: {str(exc) or type(exc).__name__}")

    await asyncio.gather(*[_one(rid) for rid in repo_ids[:limit]])
    return {"enriched": enriched, "errors": errors}

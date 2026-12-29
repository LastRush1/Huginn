from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from .config import get_github_token
from .db import get_conn, get_topic, list_topics, mark_topic_scanned, utcnow_iso

GITHUB_API = "https://api.github.com"

# Trendshift-inspired anti-noise patterns (lists, cheatsheets, SEO/NSFW spam farms)
NOISE_NAME_RE = re.compile(
    r"(^awesome[-_]|[-_]awesome$|cheatsheet|cheat[-_]sheet|interview[-_]questions|"
    r"roadmap|study[-_]guide|curated[-_]list|reading[-_]list|free[-_]books|"
    r"\bnsfw\b|hentai|futa|futanari|porn|no[-_]filter|uncensored|crack|keygen)",
    re.IGNORECASE,
)
NOISE_DESC_RE = re.compile(
    r"(\bawesome list\b|\bcurated list\b|\bcheat\s?sheet\b|\binterview questions\b|"
    r"\bcollection of links\b|\breading list\b|\bstudy notes\b|\bmirror of\b|"
    r"\breviews and comparisons\b|\bcompare ai\b|\bfull guides:\b|\bnsfw\b|"
    r"\bai companions\b|\bfree generator\b|\bread full reviews\b)",
    re.IGNORECASE,
)
NOISE_TOPIC_RE = re.compile(
    r"(nsfw|futa|futanari|hentai|porn|uncensored|ai-girlfriend|ai-boyfriend|crack|keygen)",
    re.IGNORECASE,
)


def _github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Huginn-GitHub-Radar/0.1",
    }
    token = get_github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_iso(ts: str) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def is_noise_repo(item: dict[str, Any]) -> bool:
    """Filter out awesome-lists, forks, archived repos, dead repos, and SEO/NSFW star-farm spam."""
    if item.get("fork") or item.get("archived") or item.get("disabled"):
        return True

    name = item.get("name") or ""
    desc = item.get("description") or ""
    topics = item.get("topics") or []
    if NOISE_NAME_RE.search(name) or NOISE_DESC_RE.search(desc):
        return True
    if any(NOISE_TOPIC_RE.search(str(t)) for t in topics):
        return True

    language = (item.get("language") or "").strip()
    stars = int(item.get("stargazers_count") or item.get("stars") or 0)
    forks = int(item.get("forks_count") or item.get("forks") or 0)
    size = int(item.get("size") or 0)

    # Filter out repos with no detected code language (almost always markdown spam / link farms)
    if not language and (size < 300 or stars >= 150 or forks < 10):
        return True

    # Filter out bot-farmed star spikes (e.g. 2600 stars with 4 forks = 0.15% fork ratio)
    if stars >= 500 and (forks / max(stars, 1)) < 0.008:
        return True

    # Filter out dead repositories (no commits/pushes in the last 60 days)
    pushed_at = _parse_iso(item.get("pushed_at") or "")
    days_since_push = (datetime.now(timezone.utc) - pushed_at).total_seconds() / 86400
    if days_since_push > 60:
        return True

    return False


def purge_noise_repos() -> int:
    """Remove previously saved repos that match current anti-noise / anti-spam rules."""
    removed = 0
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, description, language, topics_json, stars, forks, pushed_at FROM repos"
        ).fetchall()
        to_delete: list[int] = []
        for row in rows:
            item = {
                "name": row["name"],
                "description": row["description"],
                "language": row["language"],
                "topics": json.loads(row["topics_json"] or "[]"),
                "stars": row["stars"],
                "forks": row["forks"],
                "pushed_at": row["pushed_at"],
                "size": 0,
            }
            if is_noise_repo(item):
                to_delete.append(int(row["id"]))
        if to_delete:
            placeholders = ",".join("?" for _ in to_delete)
            conn.execute(f"DELETE FROM repos WHERE id IN ({placeholders})", to_delete)
            removed = len(to_delete)
    return removed


def _build_queries(topic: dict[str, Any]) -> list[str]:
    """
    Build GitHub Search API queries respecting the 5-OR / 256-char limit.
    Runs two lenses:
      1) Freshly created repos gaining stars quickly
      2) Slightly older repos with recent pushes (catching sleepers waking up)
    """
    keywords: list[str] = [k.strip() for k in topic.get("keywords", []) if k.strip()]
    if not keywords:
        return []

    min_stars = max(1, int(topic.get("min_stars", 30)))
    max_stars = max(min_stars + 10, int(topic.get("max_stars", 20000)))
    days_back = max(7, int(topic.get("days_back", 120)))
    language = (topic.get("language") or "").strip()

    now = datetime.now(timezone.utc)
    created_cutoff = (now - timedelta(days=days_back)).strftime("%Y-%m-%d")
    pushed_cutoff = (now - timedelta(days=30)).strftime("%Y-%m-%d")

    base_filters = [
        "fork:false",
        "archived:false",
        f"stars:{min_stars}..{max_stars}",
        f"pushed:>={pushed_cutoff}",
    ]
    if language:
        base_filters.append(f"language:{language}")

    # Group keywords into chunks of 3 so we stay well within GitHub's query limits
    queries: list[str] = []
    for i in range(0, min(len(keywords), 6), 3):
        chunk = keywords[i : i + 3]
        terms = []
        for kw in chunk:
            if " " in kw:
                terms.append(f'"{kw}"')
            else:
                terms.append(kw)
        kw_expr = " OR ".join(terms)
        if len(terms) > 1:
            kw_expr = f"({kw_expr})"

        # Query focusing on newly created fast-rising repos
        q_new = f"{kw_expr} created:>={created_cutoff} {' '.join(base_filters)}"
        queries.append(q_new)

    return queries


def _compute_metrics(
    *,
    stars: int,
    forks: int,
    created_at_str: str,
    pushed_at_str: str,
    snapshots: list[dict[str, Any]],
) -> tuple[float, int, float, float, str]:
    """
    Returns (stars_per_day, star_delta, growth_pct, momentum_score, lens).
    Uses real snapshot deltas when available, and age-normalized velocity on first scan.
    """
    now = datetime.now(timezone.utc)
    created_at = _parse_iso(created_at_str)
    pushed_at = _parse_iso(pushed_at_str)

    age_days = max((now - created_at).total_seconds() / 86400.0, 1.0)
    days_since_push = max((now - pushed_at).total_seconds() / 86400.0, 0.0)

    baseline_velocity = stars / age_days
    star_delta = 0
    growth_pct = 0.0
    recent_velocity = 0.0

    # Check real star growth from stored snapshots (preferring a snapshot from 1-7 days ago)
    if snapshots:
        window_start = now - timedelta(days=7)
        recent_snaps = [s for s in snapshots if _parse_iso(s["captured_at"]) >= window_start]
        ref = recent_snaps[0] if recent_snaps else snapshots[0]
        ref_time = _parse_iso(ref["captured_at"])
        elapsed_days = (now - ref_time).total_seconds() / 86400.0
        if elapsed_days >= 0.05:  # at least ~1.2 hours between snapshots
            star_delta = max(0, stars - int(ref["stars"]))
            if int(ref["stars"]) > 0:
                growth_pct = round((star_delta / int(ref["stars"])) * 100.0, 1)
            recent_velocity = star_delta / max(elapsed_days, 0.25)

    stars_per_day = round(max(baseline_velocity, recent_velocity), 2)

    # Freshness bonus: young repos gaining stars fast get a strong lift
    if age_days <= 14:
        freshness_bonus = 26.0
    elif age_days <= 45:
        freshness_bonus = 18.0
    elif age_days <= 120:
        freshness_bonus = 10.0
    else:
        freshness_bonus = 2.0

    # Activity & engagement bonuses
    activity_bonus = 10.0 if days_since_push <= 7 else (5.0 if days_since_push <= 21 else 0.0)
    fork_ratio = min(forks / max(stars, 1), 0.35)
    engagement_bonus = fork_ratio * 25.0
    delta_bonus = math.log1p(max(star_delta, 0)) * 9.0
    velocity_score = math.log1p(max(stars_per_day, 0.0)) * 22.0

    momentum_score = round(
        velocity_score + freshness_bonus + activity_bonus + engagement_bonus + delta_bonus,
        2,
    )

    # Classify into Rising (early breakout) vs Hot (established traction)
    if stars <= 2500 or (stars <= 5000 and (age_days <= 90 or growth_pct >= 15.0)):
        lens = "rising"
    else:
        lens = "hot"

    return stars_per_day, star_delta, growth_pct, momentum_score, lens


def _upsert_repo_from_github(item: dict[str, Any], topic_slug: str) -> tuple[int, bool]:
    """Upsert repo, attach topic, record snapshot if needed. Returns (repo_id, is_new)."""
    now_iso = utcnow_iso()
    github_id = int(item["id"])
    stars = int(item.get("stargazers_count") or 0)
    forks = int(item.get("forks_count") or 0)
    open_issues = int(item.get("open_issues_count") or 0)
    created_at = item.get("created_at") or now_iso
    pushed_at = item.get("pushed_at") or now_iso
    license_obj = item.get("license") or {}
    license_name = license_obj.get("spdx_id") or license_obj.get("name") or ""
    if license_name == "NOASSERTION":
        license_name = ""

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM repos WHERE github_id = ?", (github_id,)
        ).fetchone()
        is_new = existing is None

        if existing:
            repo_id = int(existing["id"])
            snap_rows = conn.execute(
                "SELECT stars, captured_at FROM star_snapshots WHERE repo_id = ? ORDER BY captured_at ASC",
                (repo_id,),
            ).fetchall()
            snapshots = [dict(r) for r in snap_rows]
        else:
            repo_id = -1
            snapshots = []

        stars_per_day, star_delta, growth_pct, momentum_score, lens = _compute_metrics(
            stars=stars,
            forks=forks,
            created_at_str=created_at,
            pushed_at_str=pushed_at,
            snapshots=snapshots,
        )

        if is_new:
            cur = conn.execute(
                """
                INSERT INTO repos (
                    github_id, full_name, name, owner, owner_avatar, html_url,
                    homepage, description, language, license_name, topics_json,
                    stars, forks, open_issues, created_at, pushed_at,
                    first_seen_at, last_seen_at, stars_per_day, star_delta,
                    growth_pct, momentum_score, lens
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    github_id,
                    item.get("full_name") or "",
                    item.get("name") or "",
                    (item.get("owner") or {}).get("login") or "",
                    (item.get("owner") or {}).get("avatar_url") or "",
                    item.get("html_url") or "",
                    item.get("homepage") or "",
                    item.get("description") or "",
                    item.get("language") or "",
                    license_name,
                    json.dumps(item.get("topics") or [], ensure_ascii=False),
                    stars,
                    forks,
                    open_issues,
                    created_at,
                    pushed_at,
                    now_iso,
                    now_iso,
                    stars_per_day,
                    star_delta,
                    growth_pct,
                    momentum_score,
                    lens,
                ),
            )
            repo_id = int(cur.lastrowid)
        else:
            conn.execute(
                """
                UPDATE repos
                SET full_name = ?, description = ?, homepage = ?, language = ?,
                    license_name = ?, topics_json = ?, stars = ?, forks = ?,
                    open_issues = ?, pushed_at = ?, last_seen_at = ?,
                    stars_per_day = ?, star_delta = ?, growth_pct = ?,
                    momentum_score = ?, lens = ?
                WHERE id = ?
                """,
                (
                    item.get("full_name") or "",
                    item.get("description") or "",
                    item.get("homepage") or "",
                    item.get("language") or "",
                    license_name,
                    json.dumps(item.get("topics") or [], ensure_ascii=False),
                    stars,
                    forks,
                    open_issues,
                    pushed_at,
                    now_iso,
                    stars_per_day,
                    star_delta,
                    growth_pct,
                    momentum_score,
                    lens,
                    repo_id,
                ),
            )

        conn.execute(
            "INSERT OR IGNORE INTO repo_topics (repo_id, topic_slug) VALUES (?, ?)",
            (repo_id, topic_slug),
        )

        # Save snapshot if none exists yet, or >= 6 hours passed, or stars changed noticeably
        should_snapshot = True
        if snapshots:
            last_snap = snapshots[-1]
            hours_since = (
                datetime.now(timezone.utc) - _parse_iso(last_snap["captured_at"])
            ).total_seconds() / 3600.0
            if hours_since < 6.0 and abs(stars - int(last_snap["stars"])) < 5:
                should_snapshot = False

        if should_snapshot:
            conn.execute(
                "INSERT INTO star_snapshots (repo_id, stars, forks, captured_at) VALUES (?, ?, ?, ?)",
                (repo_id, stars, forks, now_iso),
            )

    return repo_id, is_new


async def scan_topic(slug: str, per_query: int = 20) -> dict[str, Any]:
    topic = get_topic(slug)
    if not topic:
        raise ValueError(f"Topic '{slug}' not found")

    queries = _build_queries(topic)
    seen_ids: set[int] = set()
    added = 0
    updated = 0
    filtered_out = 0
    rate_remaining: int | None = None
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=20.0, headers=_github_headers()) as client:
        for query in queries:
            try:
                resp = await client.get(
                    f"{GITHUB_API}/search/repositories",
                    params={
                        "q": query,
                        "sort": "stars",
                        "order": "desc",
                        "per_page": per_query,
                    },
                )
                rem = resp.headers.get("X-RateLimit-Remaining")
                if rem is not None and rem.isdigit():
                    rate_remaining = int(rem)

                if resp.status_code == 403:
                    errors.append(
                        "Превышен лимит GitHub API. Добавьте бесплатный GITHUB_TOKEN в Настройках (5000 req/ч вместо 60)."
                    )
                    break
                if resp.status_code != 200:
                    errors.append(f"GitHub API HTTP {resp.status_code}: {resp.text[:160]}")
                    continue

                payload = resp.json()
                for item in payload.get("items", []):
                    gid = int(item["id"])
                    if gid in seen_ids:
                        continue
                    seen_ids.add(gid)

                    if is_noise_repo(item):
                        filtered_out += 1
                        continue

                    _, is_new = _upsert_repo_from_github(item, slug)
                    if is_new:
                        added += 1
                    else:
                        updated += 1
            except httpx.HTTPError as exc:
                errors.append(f"Ошибка сети GitHub: {exc}")

    mark_topic_scanned(slug)
    return {
        "topic": slug,
        "added": added,
        "updated": updated,
        "filtered_out": filtered_out,
        "rate_remaining": rate_remaining,
        "errors": errors,
    }


async def scan_all_topics() -> dict[str, Any]:
    topics = list_topics()
    results = []
    total_added = 0
    total_updated = 0
    total_filtered = 0
    errors: list[str] = []
    rate_remaining: int | None = None

    for t in topics:
        res = await scan_topic(t["slug"])
        results.append(res)
        total_added += res["added"]
        total_updated += res["updated"]
        total_filtered += res["filtered_out"]
        if res["rate_remaining"] is not None:
            rate_remaining = res["rate_remaining"]
        if res["errors"]:
            errors.extend(res["errors"])
            if any("лимит GitHub API" in e for e in res["errors"]):
                break

    return {
        "scanned_topics": len(results),
        "added": total_added,
        "updated": total_updated,
        "filtered_out": total_filtered,
        "rate_remaining": rate_remaining,
        "errors": errors,
        "details": results,
    }


async def fetch_readme(full_name: str, max_chars: int = 10000) -> str:
    """Fetch raw README.md from GitHub and trim noisy badges/HTML."""
    headers = _github_headers()
    headers["Accept"] = "application/vnd.github.raw+json"
    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        resp = await client.get(f"{GITHUB_API}/repos/{full_name}/readme")
        if resp.status_code != 200:
            return ""
        text = resp.text

    # Remove HTML img/badge blocks and excessive blank lines to keep prompt dense
    text = re.sub(r"<img[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:max_chars]


async def check_github_rate_limit() -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0, headers=_github_headers()) as client:
        resp = await client.get(f"{GITHUB_API}/rate_limit")
        if resp.status_code != 200:
            return {"ok": False, "status": resp.status_code}
        data = resp.json()
        core = data.get("resources", {}).get("core", {})
        search = data.get("resources", {}).get("search", {})
        return {
            "ok": True,
            "authenticated": bool(get_github_token()),
            "core_remaining": core.get("remaining"),
            "core_limit": core.get("limit"),
            "search_remaining": search.get("remaining"),
            "search_limit": search.get("limit"),
        }


async def find_similar_repos(repo_id: int, limit: int = 8) -> list[dict[str, Any]]:
    """Find direct GitHub alternatives to a given repo based on its topics/keywords."""
    from .db import get_repo_by_id

    repo = get_repo_by_id(repo_id)
    if not repo:
        raise ValueError(f"Репозиторий #{repo_id} не найден")

    topics = [t for t in (repo.get("topics") or []) if len(str(t)) >= 3][:3]
    if topics:
        kw_expr = " ".join(topics[:2]) if len(topics) >= 2 else topics[0]
    else:
        words = [
            w for w in re.findall(r"[a-zA-Z0-9-]{4,}", repo.get("description") or repo["name"])
            if w.lower() not in ("with", "from", "that", "this", "your", "open", "source", "tool")
        ][:3]
        kw_expr = " ".join(words) or repo["name"]

    query = f"{kw_expr} fork:false archived:false stars:>20"
    results: list[dict[str, Any]] = []
    target_gid = int(repo["github_id"])
    target_cats = repo.get("categories") or []
    attach_cat = target_cats[0] if target_cats else None

    async with httpx.AsyncClient(timeout=15.0, headers=_github_headers()) as client:
        resp = await client.get(
            f"{GITHUB_API}/search/repositories",
            params={"q": query, "sort": "stars", "order": "desc", "per_page": 18},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"GitHub Search HTTP {resp.status_code}")

        for item in resp.json().get("items", []):
            if int(item["id"]) == target_gid:
                continue
            if is_noise_repo(item):
                continue

            if attach_cat:
                sim_id, _ = _upsert_repo_from_github(item, attach_cat)
                hydrated = get_repo_by_id(sim_id)
                if hydrated:
                    results.append(hydrated)
            else:
                results.append(
                    {
                        "id": None,
                        "full_name": item.get("full_name"),
                        "html_url": item.get("html_url"),
                        "description": item.get("description") or "",
                        "language": item.get("language") or "",
                        "stars": int(item.get("stargazers_count") or 0),
                        "forks": int(item.get("forks_count") or 0),
                    }
                )
            if len(results) >= limit:
                break

    return results

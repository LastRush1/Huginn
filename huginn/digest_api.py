from __future__ import annotations

from typing import Any

from .translator import resolve_target_lang


def serialize_digest_item(repo: dict[str, Any], lang: str = "ru") -> dict[str, Any]:
    """Compact, high-signal repo payload tailored for AI agents and bots."""
    desc = (repo.get("description") or "").strip()
    eff_lang = resolve_target_lang(desc, lang)
    tr = (repo.get("translations") or {}).get(eff_lang)
    summary = repo.get("summary")

    item: dict[str, Any] = {
        "id": repo["id"],
        "full_name": repo["full_name"],
        "url": repo["html_url"],
        "lens": repo["lens"],
        "language": repo.get("language") or None,
        "license": repo.get("license_name") or None,
        "stars": repo["stars"],
        "forks": repo["forks"],
        "stars_per_day": repo["stars_per_day"],
        "star_delta_7d": repo["star_delta"],
        "growth_pct_7d": repo["growth_pct"],
        "momentum_score": repo["momentum_score"],
        "created_at": repo["created_at"],
        "categories": repo.get("categories") or [],
        "description": desc,
        "translated_description": tr["translated_text"] if tr else None,
        "summary": None,
    }

    if summary:
        item["summary"] = {
            "headline": summary.get("headline"),
            "what_is_it": summary.get("what_is_it"),
            "where_useful": summary.get("where_useful"),
            "whats_interesting": summary.get("whats_interesting"),
            "how_to_use": summary.get("how_to_use"),
            "install_cmd": summary.get("install_cmd"),
            "requirements": summary.get("requirements"),
            "tags": summary.get("tags") or [],
            "model": summary.get("model_name"),
        }

    return item


def render_digest_markdown(
    items: list[dict[str, Any]],
    *,
    title: str = "Huginn — Дайджест трендов GitHub",
) -> str:
    """Render a clean Markdown digest that any AI agent or bot can return verbatim."""
    lines: list[str] = [f"# {title}", ""]
    if not items:
        lines.append("_Подходящих проектов пока нет. Попробуйте запустить с параметром `scan=true`._")
        return "\n".join(lines)

    for idx, it in enumerate(items, start=1):
        badge = "RISING" if it["lens"] == "rising" else "HOT"
        delta = (
            f"+{it['star_delta_7d']} ({it['growth_pct_7d']}%)"
            if it["star_delta_7d"] > 0
            else f"~{it['stars_per_day']}/день"
        )
        lang_part = f" | {it['language']}" if it.get("language") else ""
        lic_part = f" | {it['license']}" if it.get("license") else ""

        lines.append(f"## {idx}. [{it['full_name']}]({it['url']}) `[{badge}]`")
        lines.append(
            f"**★ {it['stars']}** ({delta}) | Форки: {it['forks']} | Импульс: {it['momentum_score']}{lang_part}{lic_part}"
        )
        lines.append("")

        s = it.get("summary")
        if s:
            if s.get("headline"):
                lines.append(f"**{s['headline']}**")
                lines.append("")
            if s.get("what_is_it"):
                lines.append(f"- **Что это:** {s['what_is_it']}")
            if s.get("where_useful"):
                lines.append(f"- **Где полезно:** {s['where_useful']}")
            if s.get("whats_interesting"):
                lines.append(f"- **Что интересного:** {s['whats_interesting']}")
            if s.get("how_to_use"):
                lines.append(f"- **Как использовать:** {s['how_to_use']}")
            if s.get("install_cmd"):
                lines.append(f"- **Команда:** `{s['install_cmd']}`")
            if s.get("requirements"):
                lines.append(f"- **Требования:** {s['requirements']}")
        else:
            text = it.get("translated_description") or it.get("description") or "Без описания."
            lines.append(text)

        lines.append("")

    return "\n".join(lines).strip() + "\n"


def render_obsidian_markdown(
    items: list[dict[str, Any]],
    *,
    title: str = "Huginn — Дайджест GitHub",
    topic: str | None = None,
) -> str:
    """Render Markdown with YAML frontmatter ready to drop into an Obsidian vault."""
    from datetime import datetime, timezone

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    tags = ["huginn", "github-digest"]
    if topic:
        tags.append(topic)
    frontmatter = [
        "---",
        f'title: "{title}"',
        f"date: {today}",
        "source: Huginn",
        f"tags: [{', '.join(tags)}]",
        f"count: {len(items)}",
        "---",
        "",
    ]
    return "\n".join(frontmatter) + render_digest_markdown(items, title=title)

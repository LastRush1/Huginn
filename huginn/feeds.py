from __future__ import annotations

from datetime import datetime, timezone
from email.utils import format_datetime
from typing import Any
from xml.sax.saxutils import escape

import httpx

from .config import get_telegram_bot_token, get_telegram_chat_id, is_telegram_configured
from .digest_api import serialize_digest_item


def _rfc822_now() -> str:
    return format_datetime(datetime.now(timezone.utc))


def _rfc822_iso(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return format_datetime(dt)
    except Exception:
        return _rfc822_now()


def build_rss_xml(
    repos: list[dict[str, Any]],
    *,
    title: str = "Huginn — Радар трендов GitHub",
    site_url: str = "http://127.0.0.1:8000",
    lang: str = "ru",
) -> str:
    items_xml: list[str] = []
    for repo in repos:
        it = serialize_digest_item(repo, lang=lang)
        s = it.get("summary")
        item_title = f"{it['full_name']} (★ {it['stars']})"
        if s and s.get("headline"):
            item_title = f"{it['full_name']} — {s['headline']}"

        parts: list[str] = []
        if repo.get("preview_image"):
            parts.append(
                f'<p><img src="{escape(repo["preview_image"])}" alt="{escape(it["full_name"])}" style="max-width:640px;"/></p>'
            )
        parts.append(
            f"<p><b>★ {it['stars']}</b> (~{it['stars_per_day']}/день) | "
            f"Форки: {it['forks']} | Язык: {escape(it.get('language') or '—')}</p>"
        )
        if s:
            if s.get("what_is_it"):
                parts.append(f"<p><b>Что это:</b> {escape(s['what_is_it'])}</p>")
            if s.get("where_useful"):
                parts.append(f"<p><b>Где полезно:</b> {escape(s['where_useful'])}</p>")
            if s.get("whats_interesting"):
                parts.append(f"<p><b>Что интересного:</b> {escape(s['whats_interesting'])}</p>")
            if s.get("how_to_use"):
                parts.append(f"<p><b>Как использовать:</b> {escape(s['how_to_use'])}</p>")
            if s.get("install_cmd"):
                parts.append(f"<pre><code>{escape(s['install_cmd'])}</code></pre>")
        else:
            desc = it.get("translated_description") or it.get("description") or ""
            parts.append(f"<p>{escape(desc)}</p>")

        desc_html = "".join(parts)
        pub_date = _rfc822_iso(repo.get("last_seen_at") or repo.get("created_at") or "")
        items_xml.append(
            f"""    <item>
      <title>{escape(item_title)}</title>
      <link>{escape(it['url'])}</link>
      <guid isPermaLink="true">{escape(it['url'])}</guid>
      <pubDate>{pub_date}</pubDate>
      <description><![CDATA[{desc_html}]]></description>
    </item>"""
        )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>{escape(title)}</title>
    <link>{escape(site_url)}</link>
    <description>Свежие быстрорастущие репозитории GitHub с ИИ-выжимками от Huginn</description>
    <language>ru</language>
    <lastBuildDate>{_rfc822_now()}</lastBuildDate>
{chr(10).join(items_xml)}
  </channel>
</rss>
"""


def _html_escape(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def format_telegram_digest(
    repos: list[dict[str, Any]],
    *,
    title: str = "Huginn — Дайджест GitHub",
    lang: str = "ru",
) -> str:
    lines: list[str] = [f"<b>🦅 {_html_escape(title)}</b>", ""]
    for idx, repo in enumerate(repos[:8], start=1):
        it = serialize_digest_item(repo, lang=lang)
        badge = "🔥" if it["lens"] == "rising" else "⚡"
        delta = f"+{it['star_delta_7d']}" if it["star_delta_7d"] > 0 else f"~{it['stars_per_day']}/д"
        hn_part = f" | 🟠 HN {repo['hn_points']}" if repo.get("hn_points") else ""
        lines.append(
            f'{idx}. {badge} <a href="{it["url"]}"><b>{_html_escape(it["full_name"])}</b></a> — '
            f'★ {it["stars"]} ({delta}){hn_part}'
        )
        s = it.get("summary")
        if s and s.get("what_is_it"):
            lines.append(f"   {_html_escape(s['what_is_it'])}")
            if s.get("install_cmd"):
                lines.append(f"   <code>{_html_escape(s['install_cmd'])}</code>")
        else:
            text = it.get("translated_description") or it.get("description") or ""
            if text:
                lines.append(f"   {_html_escape(text[:220])}")
        lines.append("")

    return "\n".join(lines).strip()[:4000]


async def send_telegram_digest(
    repos: list[dict[str, Any]],
    *,
    title: str = "Huginn — Дайджест GitHub",
    lang: str = "ru",
) -> dict[str, Any]:
    if not is_telegram_configured():
        raise RuntimeError(
            "Telegram не настроен. Укажите TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID в Настройках."
        )
    if not repos:
        raise RuntimeError("Нет проектов для отправки в Telegram.")

    token = get_telegram_bot_token()
    chat_id = get_telegram_chat_id()
    message_html = format_telegram_digest(repos, title=title, lang=lang)

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message_html,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )
        data = resp.json()
        if resp.status_code != 200 or not data.get("ok"):
            raise RuntimeError(f"Telegram API: {data.get('description') or resp.status_code}")

    return {"sent": True, "count": min(len(repos), 8), "message_id": (data.get("result") or {}).get("message_id")}

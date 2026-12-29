from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import DB_PATH

DEFAULT_TOPICS: list[dict[str, Any]] = [
    {
        "slug": "voice-ai",
        "name": "Голос и аудио ИИ",
        "icon": "🎙️",
        "description": "Синтез речи (TTS), клонирование голоса, распознавание и аудио-модели",
        "keywords": ["text-to-speech", "voice-cloning", "tts", "speech-synthesis", "voice-ai"],
        "language": "",
        "min_stars": 30,
        "max_stars": 15000,
        "days_back": 120,
    },
    {
        "slug": "video-ai",
        "name": "Видео и анимация ИИ",
        "icon": "🎬",
        "description": "Генерация видео, анимация персонажей, монтаж и диффузионные модели",
        "keywords": ["video-generation", "text-to-video", "image-to-video", "ai-video", "comfyui"],
        "language": "",
        "min_stars": 30,
        "max_stars": 20000,
        "days_back": 120,
    },
    {
        "slug": "gamedev",
        "name": "Игры и Gamedev",
        "icon": "🎮",
        "description": "Игровые движки, инструменты разработки игр, процедурная генерация и ИИ в играх",
        "keywords": ["game-engine", "gamedev", "godot", "procedural-generation", "game-ai"],
        "language": "",
        "min_stars": 30,
        "max_stars": 15000,
        "days_back": 120,
    },
    {
        "slug": "ai-agents",
        "name": "ИИ-агенты и MCP",
        "icon": "🤖",
        "description": "Автономные агенты, MCP-серверы, браузерная автоматизация и coding-агенты",
        "keywords": ["ai-agent", "mcp-server", "coding-agent", "browser-automation", "llm-agent"],
        "language": "",
        "min_stars": 50,
        "max_stars": 25000,
        "days_back": 90,
    },
    {
        "slug": "dev-tools",
        "name": "Инструменты разработчика",
        "icon": "🛠️",
        "description": "Новые CLI-утилиты, терминальные приложения и полезные open-source инструменты",
        "keywords": ["cli-tool", "developer-tools", "tui", "local-first", "self-hosted"],
        "language": "",
        "min_stars": 40,
        "max_stars": 15000,
        "days_back": 90,
    },
    {
        "slug": "web-sites",
        "name": "Сайты и веб-инструменты",
        "icon": "🌐",
        "description": "Фреймворки, генераторы сайтов, UI-библиотеки, CMS и конструкторы веб-приложений",
        "keywords": ["web-framework", "website-builder", "ui-components", "static-site-generator", "cms"],
        "language": "",
        "min_stars": 40,
        "max_stars": 20000,
        "days_back": 120,
    },
    {
        "slug": "science",
        "name": "Научные исследования",
        "icon": "🔬",
        "description": "Научные вычисления, биоинформатика, физика, анализ научных статей и AI for Science",
        "keywords": ["scientific-computing", "bioinformatics", "arxiv", "physics-simulation", "computational-science"],
        "language": "",
        "min_stars": 25,
        "max_stars": 15000,
        "days_back": 150,
    },
    {
        "slug": "image-3d",
        "name": "Картинки и 3D ИИ",
        "icon": "🎨",
        "description": "Генерация изображений, 3D-моделей, Gaussian Splatting и плагины для Blender",
        "keywords": ["image-generation", "3d-generation", "gaussian-splatting", "blender-addon", "mesh-generation"],
        "language": "",
        "min_stars": 30,
        "max_stars": 20000,
        "days_back": 120,
    },
    {
        "slug": "music-audio",
        "name": "Музыка и звук",
        "icon": "🎵",
        "description": "Генерация музыки, обработка звука, разделение дорожек, синтезаторы и VST",
        "keywords": ["music-generation", "audio-processing", "stem-separation", "synthesizer", "vst-plugin"],
        "language": "",
        "min_stars": 25,
        "max_stars": 15000,
        "days_back": 150,
    },
    {
        "slug": "local-llm",
        "name": "Локальные LLM и инференс",
        "icon": "🧠",
        "description": "Локальный запуск моделей, квантизация, движки инференса и дообучение",
        "keywords": ["llama-cpp", "quantization", "local-llm", "vllm", "fine-tuning"],
        "language": "",
        "min_stars": 40,
        "max_stars": 25000,
        "days_back": 120,
    },
    {
        "slug": "security-osint",
        "name": "Кибербезопасность и OSINT",
        "icon": "🛡️",
        "description": "Инструменты безопасности, OSINT-разведка, пентест и сканеры уязвимостей",
        "keywords": ["cybersecurity", "osint", "pentesting", "vulnerability-scanner", "security-tools"],
        "language": "",
        "min_stars": 30,
        "max_stars": 15000,
        "days_back": 120,
    },
    {
        "slug": "robotics-hw",
        "name": "Робототехника и железо",
        "icon": "🦾",
        "description": "Роботы, ROS2, встраиваемые системы, ESP32 и прошивки",
        "keywords": ["robotics", "ros2", "embedded", "esp32", "firmware"],
        "language": "",
        "min_stars": 25,
        "max_stars": 15000,
        "days_back": 150,
    },
    {
        "slug": "data-automation",
        "name": "Данные и автоматизация",
        "icon": "📊",
        "description": "Парсинг, визуализация данных, автоматизация процессов и графы знаний",
        "keywords": ["web-scraping", "data-visualization", "workflow-automation", "etl", "knowledge-graph"],
        "language": "",
        "min_stars": 35,
        "max_stars": 20000,
        "days_back": 120,
    },
    {
        "slug": "desktop-mobile",
        "name": "Мобильные и десктоп-приложения",
        "icon": "📱",
        "description": "Кроссплатформенные приложения и фреймворки на Tauri, Flutter и Electron",
        "keywords": ["tauri", "flutter", "electron", "cross-platform", "desktop-app"],
        "language": "",
        "min_stars": 40,
        "max_stars": 20000,
        "days_back": 120,
    },
]


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '📡',
                description TEXT NOT NULL DEFAULT '',
                keywords_json TEXT NOT NULL DEFAULT '[]',
                language TEXT NOT NULL DEFAULT '',
                min_stars INTEGER NOT NULL DEFAULT 30,
                max_stars INTEGER NOT NULL DEFAULT 20000,
                days_back INTEGER NOT NULL DEFAULT 120,
                last_scanned_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS repos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                github_id INTEGER UNIQUE NOT NULL,
                full_name TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                owner TEXT NOT NULL,
                owner_avatar TEXT NOT NULL DEFAULT '',
                html_url TEXT NOT NULL,
                homepage TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT '',
                license_name TEXT NOT NULL DEFAULT '',
                topics_json TEXT NOT NULL DEFAULT '[]',
                stars INTEGER NOT NULL DEFAULT 0,
                forks INTEGER NOT NULL DEFAULT 0,
                open_issues INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                pushed_at TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                stars_per_day REAL NOT NULL DEFAULT 0.0,
                star_delta INTEGER NOT NULL DEFAULT 0,
                growth_pct REAL NOT NULL DEFAULT 0.0,
                momentum_score REAL NOT NULL DEFAULT 0.0,
                lens TEXT NOT NULL DEFAULT 'rising',
                is_bookmarked INTEGER NOT NULL DEFAULT 0,
                is_hidden INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS repo_topics (
                repo_id INTEGER NOT NULL,
                topic_slug TEXT NOT NULL,
                PRIMARY KEY (repo_id, topic_slug),
                FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_slug) REFERENCES topics(slug) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS star_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_id INTEGER NOT NULL,
                stars INTEGER NOT NULL,
                forks INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_snapshots_repo_time
                ON star_snapshots(repo_id, captured_at);

            CREATE TABLE IF NOT EXISTS summaries (
                repo_id INTEGER PRIMARY KEY,
                headline TEXT NOT NULL,
                what_is_it TEXT NOT NULL,
                where_useful TEXT NOT NULL,
                whats_interesting TEXT NOT NULL,
                how_to_use TEXT NOT NULL,
                install_cmd TEXT NOT NULL DEFAULT '',
                requirements TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL DEFAULT '[]',
                model_name TEXT NOT NULL DEFAULT '',
                generated_at TEXT NOT NULL,
                FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS translations (
                repo_id INTEGER NOT NULL,
                target_lang TEXT NOT NULL,
                source_lang TEXT NOT NULL DEFAULT 'auto',
                translated_text TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (repo_id, target_lang),
                FOREIGN KEY (repo_id) REFERENCES repos(id) ON DELETE CASCADE
            );
            """
        )

        # Safe schema migrations for existing SQLite databases
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(repos)").fetchall()
        }
        migrations = [
            ("default_branch", "TEXT NOT NULL DEFAULT 'main'"),
            ("preview_image", "TEXT NOT NULL DEFAULT ''"),
            ("latest_release", "TEXT NOT NULL DEFAULT ''"),
            ("hn_points", "INTEGER NOT NULL DEFAULT 0"),
            ("hn_url", "TEXT NOT NULL DEFAULT ''"),
            ("enriched_at", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE repos ADD COLUMN {col_name} {col_def}")

        summary_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(summaries)").fetchall()
        }
        for col_name, col_def in [
            ("hardware_fit", "TEXT NOT NULL DEFAULT ''"),
            ("hardware_note", "TEXT NOT NULL DEFAULT ''"),
        ]:
            if col_name not in summary_cols:
                conn.execute(f"ALTER TABLE summaries ADD COLUMN {col_name} {col_def}")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS topic_briefings (
                topic_slug TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                overview TEXT NOT NULL,
                picks_json TEXT NOT NULL DEFAULT '[]',
                watch_out TEXT NOT NULL DEFAULT '',
                model_name TEXT NOT NULL DEFAULT '',
                generated_at TEXT NOT NULL
            )
            """
        )

        # Seed default topics only if table is empty
        count = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
        if count == 0:
            now = utcnow_iso()
            for t in DEFAULT_TOPICS:
                conn.execute(
                    """
                    INSERT INTO topics (
                        slug, name, icon, description, keywords_json,
                        language, min_stars, max_stars, days_back, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        t["slug"],
                        t["name"],
                        t["icon"],
                        t["description"],
                        json.dumps(t["keywords"], ensure_ascii=False),
                        t["language"],
                        t["min_stars"],
                        t["max_stars"],
                        t["days_back"],
                        now,
                    ),
                )


def list_topics() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT t.*,
                   COUNT(CASE WHEN r.is_hidden = 0 THEN rt.repo_id END) AS repo_count
            FROM topics t
            LEFT JOIN repo_topics rt ON rt.topic_slug = t.slug
            LEFT JOIN repos r ON r.id = rt.repo_id
            GROUP BY t.id
            ORDER BY t.id ASC
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["keywords"] = json.loads(item.pop("keywords_json") or "[]")
            result.append(item)
        return result


def get_topic(slug: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM topics WHERE slug = ?", (slug,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["keywords"] = json.loads(item.pop("keywords_json") or "[]")
        return item


def upsert_topic(data: dict[str, Any]) -> dict[str, Any]:
    now = utcnow_iso()
    keywords_json = json.dumps(data["keywords"], ensure_ascii=False)
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM topics WHERE slug = ?", (data["slug"],)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE topics
                SET name = ?, icon = ?, description = ?, keywords_json = ?,
                    language = ?, min_stars = ?, max_stars = ?, days_back = ?
                WHERE slug = ?
                """,
                (
                    data["name"],
                    data.get("icon", "📡"),
                    data.get("description", ""),
                    keywords_json,
                    data.get("language", ""),
                    int(data.get("min_stars", 30)),
                    int(data.get("max_stars", 20000)),
                    int(data.get("days_back", 120)),
                    data["slug"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO topics (
                    slug, name, icon, description, keywords_json,
                    language, min_stars, max_stars, days_back, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["slug"],
                    data["name"],
                    data.get("icon", "📡"),
                    data.get("description", ""),
                    keywords_json,
                    data.get("language", ""),
                    int(data.get("min_stars", 30)),
                    int(data.get("max_stars", 20000)),
                    int(data.get("days_back", 120)),
                    now,
                ),
            )
    topic = get_topic(data["slug"])
    assert topic is not None
    return topic


def delete_topic(slug: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM topics WHERE slug = ?", (slug,))
        return cur.rowcount > 0


def mark_topic_scanned(slug: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE topics SET last_scanned_at = ? WHERE slug = ?",
            (utcnow_iso(), slug),
        )


def save_enrichment(
    repo_id: int,
    *,
    preview_image: str | None = None,
    latest_release: str | None = None,
    hn_points: int | None = None,
    hn_url: str | None = None,
) -> None:
    updates: list[str] = ["enriched_at = ?"]
    params: list[Any] = [utcnow_iso()]
    if preview_image is not None:
        updates.append("preview_image = ?")
        params.append(preview_image)
    if latest_release is not None:
        updates.append("latest_release = ?")
        params.append(latest_release)
    if hn_points is not None:
        updates.append("hn_points = ?")
        params.append(int(hn_points))
    if hn_url is not None:
        updates.append("hn_url = ?")
        params.append(hn_url)
    params.append(repo_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE repos SET {', '.join(updates)} WHERE id = ?", params)


def save_translation(
    repo_id: int,
    target_lang: str,
    source_lang: str,
    translated_text: str,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO translations (repo_id, target_lang, source_lang, translated_text, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(repo_id, target_lang) DO UPDATE SET
                source_lang = excluded.source_lang,
                translated_text = excluded.translated_text,
                updated_at = excluded.updated_at
            """,
            (repo_id, target_lang, source_lang, translated_text, utcnow_iso()),
        )


def save_summary(repo_id: int, summary: dict[str, Any], model_name: str) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO summaries (
                repo_id, headline, what_is_it, where_useful, whats_interesting,
                how_to_use, install_cmd, requirements, tags_json,
                hardware_fit, hardware_note, model_name, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(repo_id) DO UPDATE SET
                headline = excluded.headline,
                what_is_it = excluded.what_is_it,
                where_useful = excluded.where_useful,
                whats_interesting = excluded.whats_interesting,
                how_to_use = excluded.how_to_use,
                install_cmd = excluded.install_cmd,
                requirements = excluded.requirements,
                tags_json = excluded.tags_json,
                hardware_fit = excluded.hardware_fit,
                hardware_note = excluded.hardware_note,
                model_name = excluded.model_name,
                generated_at = excluded.generated_at
            """,
            (
                repo_id,
                summary.get("headline", ""),
                summary.get("what_is_it", ""),
                summary.get("where_useful", ""),
                summary.get("whats_interesting", ""),
                summary.get("how_to_use", ""),
                summary.get("install_cmd", ""),
                summary.get("requirements", ""),
                json.dumps(summary.get("tags", []), ensure_ascii=False),
                summary.get("hardware_fit", ""),
                summary.get("hardware_note", ""),
                model_name,
                utcnow_iso(),
            ),
        )


def save_topic_briefing(
    topic_slug: str,
    *,
    title: str,
    overview: str,
    picks: list[dict[str, Any]],
    watch_out: str,
    model_name: str,
) -> dict[str, Any]:
    key = topic_slug or "__all__"
    now = utcnow_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO topic_briefings (
                topic_slug, title, overview, picks_json, watch_out, model_name, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(topic_slug) DO UPDATE SET
                title = excluded.title,
                overview = excluded.overview,
                picks_json = excluded.picks_json,
                watch_out = excluded.watch_out,
                model_name = excluded.model_name,
                generated_at = excluded.generated_at
            """,
            (
                key,
                title,
                overview,
                json.dumps(picks, ensure_ascii=False),
                watch_out,
                model_name,
                now,
            ),
        )
    res = get_topic_briefing(topic_slug)
    assert res is not None
    return res


def get_topic_briefing(topic_slug: str | None) -> dict[str, Any] | None:
    key = topic_slug or "__all__"
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM topic_briefings WHERE topic_slug = ?", (key,)
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["picks"] = json.loads(d.pop("picks_json") or "[]")
        return d


def _get_preference_profile(conn: sqlite3.Connection) -> tuple[dict[str, float], dict[str, float]]:
    """Learn positive/negative affinity weights from bookmarked (+) and hidden (-) repos."""
    lang_weights: dict[str, float] = {}
    tag_weights: dict[str, float] = {}
    rows = conn.execute(
        "SELECT language, topics_json, is_bookmarked, is_hidden FROM repos WHERE is_bookmarked = 1 OR is_hidden = 1"
    ).fetchall()
    for r in rows:
        delta = 1.0 if r["is_bookmarked"] else -1.0
        lang = (r["language"] or "").strip().lower()
        if lang:
            lang_weights[lang] = lang_weights.get(lang, 0.0) + delta * 12.0
        for t in json.loads(r["topics_json"] or "[]"):
            tk = str(t).strip().lower()
            if tk:
                tag_weights[tk] = tag_weights.get(tk, 0.0) + delta * 8.0
    return lang_weights, tag_weights


def get_repo_by_id(repo_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM repos WHERE id = ?", (repo_id,)).fetchone()
        if not row:
            return None
        return _hydrate_repo(conn, dict(row))


def _hydrate_repo(conn: sqlite3.Connection, item: dict[str, Any]) -> dict[str, Any]:
    repo_id = item["id"]
    item["topics"] = json.loads(item.pop("topics_json") or "[]")
    item["is_bookmarked"] = bool(item["is_bookmarked"])
    item["is_hidden"] = bool(item["is_hidden"])

    cat_rows = conn.execute(
        "SELECT topic_slug FROM repo_topics WHERE repo_id = ?", (repo_id,)
    ).fetchall()
    item["categories"] = [r["topic_slug"] for r in cat_rows]

    snap_rows = conn.execute(
        """
        SELECT stars, captured_at FROM star_snapshots
        WHERE repo_id = ?
        ORDER BY captured_at ASC
        LIMIT 30
        """,
        (repo_id,),
    ).fetchall()
    item["snapshots"] = [dict(r) for r in snap_rows]

    sum_row = conn.execute(
        "SELECT * FROM summaries WHERE repo_id = ?", (repo_id,)
    ).fetchone()
    if sum_row:
        s = dict(sum_row)
        s["tags"] = json.loads(s.pop("tags_json") or "[]")
        item["summary"] = s
    else:
        item["summary"] = None

    tr_rows = conn.execute(
        """
        SELECT target_lang, source_lang, translated_text, updated_at
        FROM translations
        WHERE repo_id = ?
        """,
        (repo_id,),
    ).fetchall()
    item["translations"] = {
        r["target_lang"]: {
            "source_lang": r["source_lang"],
            "translated_text": r["translated_text"],
            "updated_at": r["updated_at"],
        }
        for r in tr_rows
    }

    return item


def list_repos(
    *,
    topic_slug: str | None = None,
    lens: str = "all",
    search: str = "",
    sort: str = "momentum",
    bookmarked_only: bool = False,
    hidden_only: bool = False,
    limit: int = 60,
) -> list[dict[str, Any]]:
    where: list[str] = []
    params: list[Any] = []

    if hidden_only:
        where.append("r.is_hidden = 1")
    else:
        where.append("r.is_hidden = 0")

    if bookmarked_only:
        where.append("r.is_bookmarked = 1")

    if lens in ("rising", "hot"):
        where.append("r.lens = ?")
        params.append(lens)
    elif lens == "weekly":
        where.append(
            "(r.star_delta > 0 OR datetime(r.created_at) >= datetime('now', '-7 days'))"
        )

    join_sql = ""
    if topic_slug:
        join_sql = "JOIN repo_topics rt ON rt.repo_id = r.id"
        where.append("rt.topic_slug = ?")
        params.append(topic_slug)

    if search.strip():
        q = f"%{search.strip().lower()}%"
        where.append(
            "(LOWER(r.full_name) LIKE ? OR LOWER(r.description) LIKE ? OR LOWER(r.topics_json) LIKE ? OR EXISTS ("
            "SELECT 1 FROM summaries s WHERE s.repo_id = r.id AND "
            "(LOWER(s.headline) LIKE ? OR LOWER(s.what_is_it) LIKE ? OR LOWER(s.where_useful) LIKE ?)))"
        )
        params.extend([q, q, q, q, q, q])

    order_map = {
        "momentum": "r.momentum_score DESC, r.stars_per_day DESC",
        "velocity": "r.stars_per_day DESC, r.momentum_score DESC",
        "delta": "r.star_delta DESC, r.stars_per_day DESC",
        "newest": "r.created_at DESC, r.stars DESC",
        "stars": "r.stars DESC",
    }
    order_by = order_map.get(sort, order_map["momentum"])

    sql = f"""
        SELECT DISTINCT r.*
        FROM repos r
        {join_sql}
        WHERE {' AND '.join(where)}
        ORDER BY {order_by}
        LIMIT ?
    """
    params.append(limit)

    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        items = [_hydrate_repo(conn, dict(row)) for row in rows]
        if sort == "personal":
            lang_w, tag_w = _get_preference_profile(conn)
            for it in items:
                boost = lang_w.get((it.get("language") or "").lower(), 0.0)
                for tk in it.get("topics") or []:
                    boost += tag_w.get(str(tk).lower(), 0.0)
                boost = max(-40.0, min(60.0, boost))
                it["personal_boost"] = round(boost, 1)
                it["personal_score"] = round(float(it.get("momentum_score") or 0.0) + boost, 2)
            items.sort(key=lambda x: x.get("personal_score", 0.0), reverse=True)
        return items


def set_repo_flags(
    repo_id: int,
    *,
    is_bookmarked: bool | None = None,
    is_hidden: bool | None = None,
) -> dict[str, Any] | None:
    updates: list[str] = []
    params: list[Any] = []
    if is_bookmarked is not None:
        updates.append("is_bookmarked = ?")
        params.append(1 if is_bookmarked else 0)
    if is_hidden is not None:
        updates.append("is_hidden = ?")
        params.append(1 if is_hidden else 0)
    if not updates:
        return get_repo_by_id(repo_id)

    params.append(repo_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE repos SET {', '.join(updates)} WHERE id = ?", params)
    return get_repo_by_id(repo_id)


def get_stats() -> dict[str, Any]:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM repos WHERE is_hidden = 0").fetchone()[0]
        rising = conn.execute(
            "SELECT COUNT(*) FROM repos WHERE is_hidden = 0 AND lens = 'rising'"
        ).fetchone()[0]
        hot = conn.execute(
            "SELECT COUNT(*) FROM repos WHERE is_hidden = 0 AND lens = 'hot'"
        ).fetchone()[0]
        summarized = conn.execute(
            """
            SELECT COUNT(*) FROM summaries s
            JOIN repos r ON r.id = s.repo_id
            WHERE r.is_hidden = 0
            """
        ).fetchone()[0]
        bookmarked = conn.execute(
            "SELECT COUNT(*) FROM repos WHERE is_hidden = 0 AND is_bookmarked = 1"
        ).fetchone()[0]
        hidden = conn.execute("SELECT COUNT(*) FROM repos WHERE is_hidden = 1").fetchone()[0]
    return {
        "total": total,
        "rising": rising,
        "hot": hot,
        "summarized": summarized,
        "bookmarked": bookmarked,
        "hidden": hidden,
    }

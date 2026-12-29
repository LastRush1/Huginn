from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from huginn.app import app
from huginn.enrichment import extract_preview_image
from huginn.github_radar import _compute_metrics, is_noise_repo
from huginn.mcp_server import TOOLS as MCP_TOOLS
from huginn.summarizer import _extract_json
from huginn.translator import resolve_target_lang


class TestHuginnCore(unittest.TestCase):
    def test_api_endpoints_and_topic_crud(self) -> None:
        with TestClient(app) as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/static/styles.css").status_code, 200)
            self.assertEqual(client.get("/static/app.js").status_code, 200)

            stats = client.get("/api/stats").json()
            self.assertEqual(stats["version"], "0.1.0")

            topics = client.get("/api/topics").json()
            self.assertGreaterEqual(len(topics), 5)

            settings = client.get("/api/settings").json()
            self.assertIn(settings["llm_provider"], ("gemini", "openai_compatible", "ollama"))

            created = client.post(
                "/api/topics",
                json={"name": "Тестовая рубрика", "keywords": ["music-ai", "audio-gen"]},
            ).json()
            self.assertEqual(created["slug"], "testovaya-rubrika")
            self.assertEqual(client.delete("/api/topics/testovaya-rubrika").status_code, 200)

            # AI agent endpoints
            llms = client.get("/llms.txt")
            self.assertEqual(llms.status_code, 200)
            self.assertIn("/api/v1/digest", llms.text)

            digest_json = client.get("/api/v1/digest?limit=5&format=json")
            self.assertEqual(digest_json.status_code, 200)
            self.assertIn("items", digest_json.json())

            digest_md = client.get("/api/v1/digest?limit=5&format=markdown")
            self.assertEqual(digest_md.status_code, 200)
            self.assertIn("# Huginn", digest_md.text)

            rss = client.get("/rss.xml?limit=5")
            self.assertEqual(rss.status_code, 200)
            self.assertIn("<rss version=\"2.0\">", rss.text)

            weekly = client.get("/api/repos?lens=weekly&limit=5")
            self.assertEqual(weekly.status_code, 200)

            personal = client.get("/api/repos?sort=personal&limit=5")
            self.assertEqual(personal.status_code, 200)

            briefing = client.get("/api/briefing")
            self.assertEqual(briefing.status_code, 200)

            export_md = client.get("/api/export/markdown?limit=5")
            self.assertEqual(export_md.status_code, 200)
            self.assertIn("source: Huginn", export_md.text)

            self.assertGreaterEqual(len(MCP_TOOLS), 5)

    def test_extract_preview_image_skips_badges(self) -> None:
        md = """
        ![Build](https://img.shields.io/badge/build-passing-green.svg)
        ![Demo](./assets/demo.gif)
        """
        url = extract_preview_image(md, "owner/repo", "main")
        self.assertEqual(url, "https://raw.githubusercontent.com/owner/repo/main/assets/demo.gif")

    def test_anti_noise_filter(self) -> None:
        now = datetime.now(timezone.utc)
        recent = (now - timedelta(days=2)).isoformat()
        old = (now - timedelta(days=120)).isoformat()

        self.assertTrue(
            is_noise_repo(
                {
                    "name": "awesome-tts",
                    "description": "curated list",
                    "language": "Python",
                    "size": 500,
                    "pushed_at": recent,
                }
            )
        )
        self.assertTrue(
            is_noise_repo(
                {
                    "name": "dead-repo",
                    "description": "old project",
                    "language": "Python",
                    "size": 500,
                    "pushed_at": old,
                }
            )
        )
        self.assertTrue(
            is_noise_repo(
                {
                    "name": "-NSFW-AI-Image-Video-Generator",
                    "description": "2026 reviews and comparisons of AI companions",
                    "language": "",
                    "stargazers_count": 2600,
                    "forks_count": 4,
                    "size": 200,
                    "pushed_at": recent,
                }
            )
        )
        self.assertTrue(
            is_noise_repo(
                {
                    "name": "bot-farm-stars",
                    "description": "Compare AI tools and read full reviews",
                    "language": "Python",
                    "stargazers_count": 3100,
                    "forks_count": 5,
                    "size": 500,
                    "pushed_at": recent,
                }
            )
        )
        self.assertFalse(
            is_noise_repo(
                {
                    "name": "real-tts-engine",
                    "description": "fast neural tts",
                    "language": "Python",
                    "stargazers_count": 450,
                    "forks_count": 40,
                    "size": 1200,
                    "pushed_at": recent,
                }
            )
        )

    def test_velocity_and_lens_scoring(self) -> None:
        now = datetime.now(timezone.utc)
        recent = (now - timedelta(days=1)).isoformat()
        spd, delta, pct, score, lens = _compute_metrics(
            stars=450,
            forks=60,
            created_at_str=(now - timedelta(days=10)).isoformat(),
            pushed_at_str=recent,
            snapshots=[{"stars": 150, "captured_at": (now - timedelta(days=3)).isoformat()}],
        )
        self.assertEqual(delta, 300)
        self.assertEqual(pct, 200.0)
        self.assertEqual(lens, "rising")
        self.assertGreater(spd, 40)
        self.assertGreater(score, 50)

    def test_extract_json_fenced(self) -> None:
        raw = '```json\n{"headline": "Тест", "what_is_it": "Описание", "tags": ["tts", "ai"]}\n```'
        parsed = _extract_json(raw)
        self.assertEqual(parsed["headline"], "Тест")
        self.assertEqual(parsed["tags"], ["tts", "ai"])

    def test_bidirectional_translation_lang_resolution(self) -> None:
        self.assertEqual(resolve_target_lang("Your own voice AI assistant", "auto"), "ru")
        self.assertEqual(resolve_target_lang("原生语音桌面 AI Agent", "auto"), "ru")
        self.assertEqual(resolve_target_lang("Голосовой ИИ ассистент для ПК", "auto"), "en")
        self.assertEqual(resolve_target_lang("Голосовой ИИ ассистент", "de"), "de")


if __name__ == "__main__":
    unittest.main()

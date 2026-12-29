# Huginn — Self-Hosted GitHub Trend Radar & AI Repo Digest

[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-GHCR-2496ED?logo=docker&logoColor=white)](https://github.com/LastRush1/Huginn/pkgs/container/huginn)

**English** | [Русский](README.ru.md)

**Huginn** is a self-hosted **GitHub Trending alternative** (inspired by Trendshift, OSS Insight, DataAIHub, and HelloGitHub). Named after Odin's raven from Norse mythology, it scouts GitHub for **fast-rising open-source repositories by your own custom topics**, filters out awesome-list and SEO star-farm spam, and turns READMEs into structured **AI news digests** using **local LLMs (Ollama, LM Studio)** or free cloud APIs (**Gemini, OpenRouter, Groq**).

![Huginn UI Preview](docs/preview.jpg)

---

## Why Huginn?

Standard GitHub Trending only filters by programming language and is often flooded with `awesome-*` lists, forks, and legacy 50k-star giants. Huginn focuses on **early breakout discovery**:

- **Custom Topic Collections:** 14 built-in topics (*Voice AI / TTS*, *Video AI*, *Gamedev*, *AI Agents & MCP*, *Web & UI*, *Scientific Research*, *Image & 3D*, *Music & Audio*, *Local LLMs*, *Security & OSINT*, *Robotics & Embedded*, *Data & Automation*, *Desktop & Mobile*, *DevTools*) — plus full CRUD to add your own topics in the UI.
- **Anti-Noise & Anti-Spam Filter:** Automatically drops `awesome-*` lists, cheatsheets, forks, archived/dead repos, NSFW/SEO directories, and bot-farmed star spikes (`>= 500 ★` with `< 0.8%` fork ratio).
- **Star Velocity & Sparklines:** Stores historical star snapshots in local SQLite (`data/huginn.db`), computes daily velocity (`★/day`), 7-day growth delta, `momentum_score`, and separates feeds into **Rising**, **Hot**, and **Weekly (7d)**.
- **4-Block AI Digests (Cached):** Reads `README.md` and generates a clean card with *What it is*, *Where it's useful*, *What's interesting*, *How to use*, a one-click copy install command, and hardware/runtime requirements.
- **Any LLM — Local or Free Cloud:**
  - **Local Ollama** (with one-click installed model discovery)
  - **OpenAI-compatible APIs** (built-in presets for **LM Studio**, **OpenRouter `:free`**, **Groq**, plus DeepSeek / vLLM / OpenAI)
  - **Google Gemini API** (free tier)
- **Universal Translation:** Translate foreign descriptions (English, Chinese, Japanese, mixed EN+ZH, Russian, etc.) into any target language with SQLite caching and zero LLM token cost.
- **Rich Signals & Views:** README screenshot/GIF previews, latest GitHub Releases, **Hacker News** discussion badges, **Hugging Face + arXiv** early signals, **Cards / Table** view toggle, **Find Similar** alternatives, **Hardware Compatibility** badges, **Editorial Morning Briefings**, **Personalized** ranking, **Obsidian Markdown export**, and **side-by-side AI comparison** of 2–4 repos.
- **Background Scheduler, RSS & Telegram:** Built-in auto-scan scheduler, `/rss.xml` feed per topic, and Telegram digest delivery.
- **Native MCP Server, AI-Agent API & CLI:** Built-in stdio **MCP server** (`python -m huginn.mcp_server`), single-call `/api/v1/digest?format=markdown` (or `json`), `/llms.txt`, OpenAPI `/docs`, and `python -m huginn.cli`.

---

## Quick Start

### Option 1: Docker (One Command)
```bash
docker run -d --name huginn \
  -p 8000:8000 \
  -v huginn_data:/app/data \
  --add-host=host.docker.internal:host-gateway \
  ghcr.io/lastrush1/huginn:latest
```
Open **`http://127.0.0.1:8000`**.  
*(To connect to Ollama running on your host machine from Docker, use `http://host.docker.internal:11434` in Settings.)*

### Option 2: Docker Compose
```bash
git clone https://github.com/LastRush1/Huginn.git
cd Huginn
cp .env.example .env
docker compose up -d --build
```

### Option 3: Local Python (3.12+)
```bash
git clone https://github.com/LastRush1/Huginn.git
cd Huginn
python -m venv .venv
# Windows:
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python run.py
# Linux / macOS:
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py
```

Open **`http://127.0.0.1:8000`** → click **⚙ Settings** to optionally add a free `GITHUB_TOKEN` (5,000 req/hr instead of 60 req/hr) and select your local **Ollama / LM Studio** or cloud LLM.

---

## Native MCP Server, AI-Agent API, RSS & CLI

Huginn ships with a zero-dependency stdio **MCP server** for Claude Desktop, Cursor, Antigravity, and other MCP clients:

```json
{
  "mcpServers": {
    "huginn": {
      "command": "python",
      "args": ["-m", "huginn.mcp_server"]
    }
  }
}
```

Tools exposed: `huginn_list_topics`, `huginn_get_digest`, `huginn_scan_topic`, `huginn_early_signals`, `huginn_compare_repos`.

REST API, RSS & CLI:

- **`GET /llms.txt`** — self-describing instructions & live topic slugs for LLM agents.
- **`GET /api/v1/digest`** — structured JSON or ready-to-paste Markdown digest:
  ```bash
  curl "http://127.0.0.1:8000/api/v1/digest?topic=voice-ai&lens=rising&limit=5&format=markdown"
  curl "http://127.0.0.1:8000/api/v1/digest?topic=science&scan=true&translate=true&format=json"
  ```
- **`GET /rss.xml`** — RSS 2.0 feed (supports `?topic=...&lens=...`).
- **`GET /docs`** — interactive OpenAPI 3.1 Swagger UI.
- **CLI (works even without the server running):**
  ```bash
  python -m huginn.cli topics
  python -m huginn.cli digest --topic local-llm --limit 5 --format markdown
  ```

---

## Windows Silent Autostart

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
# Remove from startup:
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
```

---

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)

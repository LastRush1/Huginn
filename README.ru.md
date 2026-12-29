# Huginn — Радар трендов GitHub и ИИ-дайджест

[English](README.md) | **Русский**

**Huginn** — локальный веб-радар трендов GitHub с отслеживанием скорости роста звёзд и ИИ-дайджестами на русском языке. Назван в честь ворона Одина из скандинавской мифологии, который каждый день облетает миры и приносит свежую сводку новостей.

![Интерфейс Huginn](docs/preview.jpg)

---

## Возможности

- **14 готовых рубрик + любые свои:** *Голос и аудио ИИ*, *Видео и анимация ИИ*, *Игры и Gamedev*, *ИИ-агенты и MCP*, *Сайты и веб-инструменты*, *Научные исследования*, *Картинки и 3D ИИ*, *Музыка и звук*, *Локальные LLM*, *Кибербезопасность и OSINT*, *Робототехника и железо*, *Данные и автоматизация*, *Мобильные и десктоп-приложения*, *Инструменты разработчика*.
- **Анти-шум и анти-спам фильтр:** отсекает `awesome-*` списки, шпаргалки, форки, архивы, заброшенные проекты, NSFW/SEO-каталоги и бот-накрутку звёзд (`>= 500 ★` при `< 0.8%` форков).
- **Star Velocity и история роста:** сохраняет снимки звёзд в SQLite (`data/huginn.db`), считает `★/день`, прирост за 7 дней, `momentum_score`, строит sparkline-график и делит ленту на **Взлетающие (`Rising`)**, **Горячие (`Hot`)** и **За 7 дней (`Weekly`)**.
- **ИИ-выжимка по 4 блокам:** *Что это*, *Где полезно*, *Что интересного*, *Как использовать* + команда установки с кнопкой копирования и требования к железу.
- **Локальные и бесплатные облачные LLM:**
  - **Локальная Ollama** (с автопоиском установленных моделей)
  - **OpenAI-совместимые API** — пресеты для **LM Studio**, **OpenRouter (`:free`)**, **Groq**, а также DeepSeek / vLLM / OpenAI
  - **Google Gemini API** (бесплатный тир)
- **Универсальный перевод описаний:** перевод с любого языка на любой (включая смешанный EN+ZH) с режимом **Авто `RU↔EN`** и кэшированием в SQLite.
- **Превью, релизы, Hacker News, Таблица и Сравнение:** скриншоты/GIF из `README.md`, бейджи релизов и Hacker News, переключатель **Карточки / Таблица**, сравнение 2–4 проектов бок о бок с вердиктом ИИ.
- **Автоскан, RSS и Telegram:** фоновый планировщик, лента `/rss.xml` и отправка дайджеста в Telegram.
- **API и CLI для ИИ-агентов:** `/api/v1/digest?format=markdown` (или `json`), `/llms.txt`, `/docs` и `python -m huginn.cli`.

---

## Быстрый старт

### Через Docker
```bash
docker run -d --name huginn \
  -p 8000:8000 \
  -v huginn_data:/app/data \
  --add-host=host.docker.internal:host-gateway \
  ghcr.io/lastrush1/huginn:latest
```
Или локальная сборка:
```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build
```
Для подключения к локальной Ollama хост-машины укажите URL `http://host.docker.internal:11434`.

### Локально на Python 3.12+
```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe run.py
```
Откройте **`http://127.0.0.1:8000`** → **«⚙ Настройки и ключи»** (можно добавить бесплатный `GITHUB_TOKEN` и выбрать Ollama / LM Studio / OpenRouter / Gemini).

### Автозапуск Windows
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

## Лицензия

[MIT](LICENSE)

# Huginn — GitHub Trend Radar & AI Repo Digest

> **Self-hosted GitHub Trending alternative** (inspired by Trendshift, OSS Insight, DataAIHub, and HelloGitHub) that tracks **fast-rising open-source repositories by custom topics**, measures **star velocity**, filters out awesome-list/SEO spam, and generates **structured AI digests** using **local LLMs (Ollama, LM Studio)** or free cloud APIs (**Gemini, OpenRouter, Groq**). Includes **README previews, Hacker News signals, side-by-side AI comparison, RSS feed, Telegram digest, Docker**, and an **AI-agent API (`/api/v1/digest`, `/llms.txt`)**.

**Huginn** — локальный веб-радар трендов GitHub с отслеживанием скорости роста звёзд и ИИ-дайджестами на русском языке.

Назван в честь ворона Одина из скандинавской мифологии, который каждый день облетает миры и приносит свежую сводку новостей.

---

## Зачем нужен Huginn

Стандартный GitHub Trending показывает общий срез без разбивки по вашим интересам и часто засорён `awesome`-списками, форками и старыми гигантами с десятками тысяч звёзд.

**Huginn** решает другую задачу:
- ищет **новые и резко набирающие популярность** репозитории строго по вашим тематикам (например: генерация голоса/TTS, видео ИИ, gamedev, ИИ-агенты, CLI-утилиты и любые свои разделы);
- отслеживает динамику звёзд во времени (*«было мало → резко пошло вверх»*);
- превращает сухой `README.md` каждого проекта в структурированную новостную карточку на русском: **что это**, **где полезно**, **что интересного** и **как использовать**.

---

## Возможности

- **Настраиваемые рубрики:** 5 готовых тематик из коробки (*Голос и аудио ИИ*, *Видео и анимация ИИ*, *Игры и Gamedev*, *ИИ-агенты и MCP*, *Инструменты разработчика*) + создание, редактирование и удаление своих рубрик прямо в интерфейсе.
- **Анти-шум фильтр:** автоматически отсекает `awesome-*` списки, шпаргалки, форки, архивные и заброшенные репозитории без свежих коммитов.
- **Star Velocity и история роста:** при каждом сканировании сохраняет снимки звёзд в локальную SQLite (`data/huginn.db`), считает скорость роста (`★/день`), прирост за 7 дней, итоговый `momentum_score` и рисует мини-график (sparkline) на карточке.
- **Две линзы ленты:**
  - **🔥 Взлетающие (`Rising`)** — молодые и недавно замеченные проекты с быстрым стартом;
  - **⚡ Горячие (`Hot`)** — более крупные проекты с сильным текущим импульсом.
- **ИИ-выжимка с кэшированием:** разбор каждого проекта сохраняется в БД, чтобы не тратить повторные запросы к модели. В карточку выносится готовая команда установки с кнопкой копирования и требования к железу/окружению.
- **Поддержка бесплатных облачных и локальных LLM:**
  - **Google Gemini API** (бесплатный тир в Google AI Studio);
  - **OpenAI-совместимые API** — встроенные пресеты для **OpenRouter (`:free`)**, **Groq** и локального **LM Studio** (также работают DeepSeek, OpenAI, vLLM, llama.cpp);
  - **Локальная Ollama** — с автопоиском установленных моделей.
- **Избранное и скрытие:** сохраняйте интересные проекты и убирайте лишние из ленты.

---

## Стек и структура проекта

- **Backend:** Python 3.12, FastAPI, Uvicorn, HTTPX, SQLite
- **Frontend:** Vanilla HTML/CSS/JS (без сборки Node/npm, отдаётся напрямую FastAPI)

```text
Huginn/
├── run.py                          # Точка входа (поддерживает тихий запуск через pythonw.exe)
├── huginn/
│   ├── app.py                      # FastAPI маршруты и REST API
│   ├── config.py                   # Конфигурация и работа с .env
│   ├── db.py                       # Схема SQLite, снимки звёзд, рубрики, кэш выжимок
│   ├── github_radar.py             # Поиск GitHub API, анти-шум фильтр, расчёт Star Velocity
│   └── summarizer.py               # Загрузка README и мультипровайдерный ИИ-разбор
├── static/                         # Веб-интерфейс (index.html, styles.css, app.js)
├── scripts/
│   ├── install_autostart.ps1       # Установка автозапуска при входе в Windows
│   └── uninstall_autostart.ps1     # Удаление автозапуска
└── tests/
    └── test_core.py                # Базовые тесты API, фильтра и расчёта метрик
```

---

## Установка и запуск

```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r requirements.txt
.venv\Scripts\python.exe run.py
```

После запуска откройте в браузере: **`http://127.0.0.1:8000`**

### Первичная настройка в интерфейсе

Нажмите **«⚙ Настройки и ключи»** в левой панели:
1. **GitHub Token (опционально, но рекомендуется):** без токена GitHub API даёт 60 запросов/час, с бесплатным Personal Access Token (без дополнительных прав для публичных репозиториев) — **5 000 запросов/час**.
2. **Провайдер ИИ:** выберите **Gemini**, **OpenRouter / Groq / LM Studio** или **Ollama (локально)**.

Все ключи сохраняются локально в файл `.env` (добавлен в `.gitignore` и не попадает в Git).

---

## Автозапуск при включении ПК (Windows)

Установить тихий фоновый автозапуск (через `pythonw.exe`, без окна консоли; логи пишутся в `data/huginn.log`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
```

Удалить из автозагрузки:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_autostart.ps1
```

---

## Запуск в Docker и деплой

### Локально через Docker Compose
```powershell
# Создайте пустой .env (если ещё нет)
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

docker compose up -d --build
```
Приложение откроется на `http://127.0.0.1:8000`, база данных (`data/huginn.db`) и `.env` сохраняются на хосте.  
Для подключения к локальной Ollama на хост-машине укажите в Настройках URL `http://host.docker.internal:11434`.

### Деплой для всех (Render / Railway / Hugging Face Spaces / VPS)
Репозиторий готов к деплою по `Dockerfile`:
- **Render / Railway / VPS:** подключите репозиторий GitHub, выберите тип деплоя **Docker** и при желании задайте переменные окружения (`GITHUB_TOKEN`, `LLM_PROVIDER`, `LLM_API_KEY` / `GEMINI_API_KEY`). Порт подхватывается автоматически из `PORT` или `HUGINN_PORT`.
- **Hugging Face Spaces (бесплатно):** создайте Space с SDK **Docker**, загрузите репозиторий и задайте `HUGINN_PORT=7860` в настройках Space (или `app_port: 8000` в `README.md` Space).

---

## API и CLI для ИИ-агентов и ботов

Huginn можно опрашивать напрямую без открытия сайта — из ИИ-агентов, Telegram-ботов, n8n или скриптов:

- **`GET /llms.txt`** — готовая инструкция для ИИ-агента со списком актуальных рубрик и параметрами.
- **`GET /api/v1/digest`** — единый эндпоинт дайджеста (`format=json` или готовый `format=markdown`):
  ```bash
  # Готовый Markdown-дайджест топ-5 взлетающих проектов по голосу
  curl "http://127.0.0.1:8000/api/v1/digest?topic=voice-ai&lens=rising&limit=5&format=markdown"

  # Свежий скан + перевод + JSON
  curl "http://127.0.0.1:8000/api/v1/digest?topic=science&scan=true&translate=true&limit=10&format=json"
  ```
- **`GET /docs` и `GET /openapi.json`** — интерактивная OpenAPI-документация.
- **Локальный CLI (работает даже без запущенного сервера):**
  ```powershell
  .venv\Scripts\python.exe -m huginn.cli topics
  .venv\Scripts\python.exe -m huginn.cli digest --topic voice-ai --limit 5 --format markdown
  ```

---

## Тесты

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import (
    STATIC_DIR,
    get_gemini_api_key,
    get_gemini_model,
    get_github_token,
    get_llm_api_key,
    get_llm_base_url,
    get_llm_model,
    get_llm_provider,
    get_ollama_model,
    get_ollama_url,
    is_llm_configured,
    update_env_values,
)
from .db import (
    delete_topic,
    get_stats,
    init_db,
    list_repos,
    list_topics,
    set_repo_flags,
    upsert_topic,
)
from .github_radar import (
    check_github_rate_limit,
    purge_noise_repos,
    scan_all_topics,
    scan_topic,
)
from .summarizer import list_ollama_models, summarize_repo
from .translator import (
    SUPPORTED_LANGUAGES,
    translate_repo_description,
    translate_repos_batch,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    purge_noise_repos()
    yield


app = FastAPI(title="Huginn", version=__version__, lifespan=lifespan)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _slugify(value: str) -> str:
    translit = {
        "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
        "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
        "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
        "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
        "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    }
    lowered = "".join(translit.get(ch, ch) for ch in value.lower())
    slug = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return slug or "topic"


def _mask_secret(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "••••"
    return f"{secret[:4]}••••{secret[-4:]}"


class TopicPayload(BaseModel):
    slug: str = ""
    name: str = Field(..., min_length=1, max_length=80)
    icon: str = "📡"
    description: str = ""
    keywords: list[str] = Field(..., min_length=1)
    language: str = ""
    min_stars: int = Field(default=30, ge=1, le=500000)
    max_stars: int = Field(default=20000, ge=10, le=1000000)
    days_back: int = Field(default=120, ge=7, le=1095)


class ScanPayload(BaseModel):
    topic_slug: str | None = None
    auto_summarize: int = Field(default=0, ge=0, le=10)


class SummarizePayload(BaseModel):
    force: bool = False


class SummarizeBatchPayload(BaseModel):
    topic_slug: str | None = None
    limit: int = Field(default=5, ge=1, le=15)


class TranslatePayload(BaseModel):
    target_lang: str = "auto"
    force: bool = False


class TranslateBatchPayload(BaseModel):
    repo_ids: list[int] = Field(..., min_length=1, max_length=60)
    target_lang: str = "auto"
    force: bool = False


class RepoFlagsPayload(BaseModel):
    is_bookmarked: bool | None = None
    is_hidden: bool | None = None


class SettingsPayload(BaseModel):
    github_token: str | None = None
    llm_provider: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    ollama_url: str | None = None
    ollama_model: str | None = None


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/stats")
async def api_stats() -> dict[str, Any]:
    stats = get_stats()
    stats["llm_configured"] = is_llm_configured()
    stats["llm_provider"] = get_llm_provider()
    stats["github_authenticated"] = bool(get_github_token())
    stats["version"] = __version__
    return stats


@app.get("/api/topics")
async def api_list_topics() -> list[dict[str, Any]]:
    return list_topics()


@app.post("/api/topics")
async def api_upsert_topic(payload: TopicPayload) -> dict[str, Any]:
    clean_keywords = [k.strip() for k in payload.keywords if k.strip()]
    if not clean_keywords:
        raise HTTPException(status_code=400, detail="Укажите хотя бы одно ключевое слово")
    slug = payload.slug.strip() or _slugify(payload.name)
    data = payload.model_dump()
    data["slug"] = slug
    data["keywords"] = clean_keywords
    return upsert_topic(data)


@app.delete("/api/topics/{slug}")
async def api_delete_topic(slug: str) -> dict[str, Any]:
    deleted = delete_topic(slug)
    if not deleted:
        raise HTTPException(status_code=404, detail="Рубрика не найдена")
    return {"deleted": True, "slug": slug}


@app.post("/api/scan")
async def api_scan(payload: ScanPayload) -> dict[str, Any]:
    if payload.topic_slug:
        try:
            result = await scan_topic(payload.topic_slug)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    else:
        result = await scan_all_topics()

    summarized_count = 0
    summarize_errors: list[str] = []
    if payload.auto_summarize > 0 and is_llm_configured():
        candidates = list_repos(
            topic_slug=payload.topic_slug,
            sort="momentum",
            limit=payload.auto_summarize * 3,
        )
        unsummarized = [r for r in candidates if not r.get("summary")][: payload.auto_summarize]
        for repo in unsummarized:
            try:
                await summarize_repo(repo["id"], force=False)
                summarized_count += 1
            except Exception as exc:
                summarize_errors.append(f"{repo['full_name']}: {exc}")
                break

    result["summarized"] = summarized_count
    if summarize_errors:
        result.setdefault("errors", []).extend(summarize_errors)
    return result


@app.get("/api/repos")
async def api_list_repos(
    topic: str | None = Query(default=None),
    lens: str = Query(default="all"),
    search: str = Query(default=""),
    sort: str = Query(default="momentum"),
    bookmarked: bool = Query(default=False),
    hidden: bool = Query(default=False),
    limit: int = Query(default=60, ge=1, le=200),
) -> list[dict[str, Any]]:
    return list_repos(
        topic_slug=topic or None,
        lens=lens,
        search=search,
        sort=sort,
        bookmarked_only=bookmarked,
        hidden_only=hidden,
        limit=limit,
    )


@app.post("/api/repos/{repo_id}/summarize")
async def api_summarize_repo(repo_id: int, payload: SummarizePayload) -> dict[str, Any]:
    try:
        return await summarize_repo(repo_id, force=payload.force)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/repos/summarize-batch")
async def api_summarize_batch(payload: SummarizeBatchPayload) -> dict[str, Any]:
    if not is_llm_configured():
        raise HTTPException(
            status_code=400,
            detail="LLM не настроена. Укажите ключ Gemini/OpenRouter или локальную Ollama в Настройках.",
        )

    candidates = list_repos(
        topic_slug=payload.topic_slug or None,
        sort="momentum",
        limit=payload.limit * 4,
    )
    targets = [r for r in candidates if not r.get("summary")][: payload.limit]
    done = 0
    errors: list[str] = []
    for repo in targets:
        try:
            await summarize_repo(repo["id"], force=False)
            done += 1
        except Exception as exc:
            errors.append(f"{repo['full_name']}: {exc}")
            break
    return {"summarized": done, "requested": len(targets), "errors": errors}


@app.patch("/api/repos/{repo_id}")
async def api_update_repo_flags(repo_id: int, payload: RepoFlagsPayload) -> dict[str, Any]:
    repo = set_repo_flags(
        repo_id,
        is_bookmarked=payload.is_bookmarked,
        is_hidden=payload.is_hidden,
    )
    if not repo:
        raise HTTPException(status_code=404, detail="Репозиторий не найден")
    return repo


@app.get("/api/settings")
async def api_get_settings() -> dict[str, Any]:
    return {
        "github_token_set": bool(get_github_token()),
        "github_token_masked": _mask_secret(get_github_token()),
        "llm_provider": get_llm_provider(),
        "llm_configured": is_llm_configured(),
        "gemini_api_key_set": bool(get_gemini_api_key()),
        "gemini_api_key_masked": _mask_secret(get_gemini_api_key()),
        "gemini_model": get_gemini_model(),
        "llm_base_url": get_llm_base_url(),
        "llm_api_key_set": bool(get_llm_api_key()),
        "llm_api_key_masked": _mask_secret(get_llm_api_key()),
        "llm_model": get_llm_model(),
        "ollama_url": get_ollama_url(),
        "ollama_model": get_ollama_model(),
    }


@app.post("/api/settings")
async def api_save_settings(payload: SettingsPayload) -> dict[str, Any]:
    updates: dict[str, str] = {}
    if payload.github_token is not None and payload.github_token != "__KEEP__":
        updates["GITHUB_TOKEN"] = payload.github_token
    if payload.llm_provider in ("gemini", "openai_compatible", "ollama"):
        updates["LLM_PROVIDER"] = payload.llm_provider
    if payload.gemini_api_key is not None and payload.gemini_api_key != "__KEEP__":
        updates["GEMINI_API_KEY"] = payload.gemini_api_key
    if payload.gemini_model is not None:
        updates["GEMINI_MODEL"] = payload.gemini_model
    if payload.llm_base_url is not None:
        updates["LLM_BASE_URL"] = payload.llm_base_url
    if payload.llm_api_key is not None and payload.llm_api_key != "__KEEP__":
        updates["LLM_API_KEY"] = payload.llm_api_key
    if payload.llm_model is not None:
        updates["LLM_MODEL"] = payload.llm_model
    if payload.ollama_url is not None:
        updates["OLLAMA_URL"] = payload.ollama_url
    if payload.ollama_model is not None:
        updates["OLLAMA_MODEL"] = payload.ollama_model

    if updates:
        update_env_values(updates)
    return await api_get_settings()


@app.get("/api/github/rate-limit")
async def api_github_rate_limit() -> dict[str, Any]:
    return await check_github_rate_limit()


@app.get("/api/ollama/models")
async def api_ollama_models() -> dict[str, Any]:
    models = await list_ollama_models()
    return {"models": models, "ollama_url": get_ollama_url()}


@app.get("/api/languages")
async def api_languages() -> dict[str, str]:
    return SUPPORTED_LANGUAGES


@app.post("/api/repos/{repo_id}/translate")
async def api_translate_repo(repo_id: int, payload: TranslatePayload) -> dict[str, Any]:
    try:
        return await translate_repo_description(
            repo_id,
            target_lang=payload.target_lang,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/repos/translate-batch")
async def api_translate_batch(payload: TranslateBatchPayload) -> dict[str, Any]:
    return await translate_repos_batch(
        payload.repo_ids,
        target_lang=payload.target_lang,
        force=payload.force,
    )

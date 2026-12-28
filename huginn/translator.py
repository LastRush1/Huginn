from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from .db import get_repo_by_id, save_translation

CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")

SUPPORTED_LANGUAGES: dict[str, str] = {
    "auto": "Авто (→ RU / RU → EN)",
    "ru": "Русский",
    "en": "English",
    "uk": "Українська",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "zh-CN": "中文 (简体)",
    "ja": "日本語",
    "ko": "한국어",
    "pt": "Português",
    "it": "Italiano",
    "tr": "Türkçe",
    "pl": "Polski",
}


def resolve_target_lang(text: str, requested_lang: str) -> str:
    """
    If requested_lang == 'auto':
      - Russian text (mostly Cyrillic) -> 'en'
      - Any other language (English, Chinese, Japanese, mixed, etc.) -> 'ru'
    Otherwise use the explicitly requested target language.
    """
    req = (requested_lang or "auto").strip()
    if req != "auto":
        return req

    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "ru"
    cyrillic_count = len(CYRILLIC_RE.findall(text))
    if cyrillic_count / len(letters) >= 0.4:
        return "en"
    return "ru"


async def translate_text(text: str, target_lang: str = "auto") -> tuple[str, str, str]:
    """
    Translate arbitrary text from any detected language to target_lang using
    Google Translate public endpoint (zero API key, zero LLM tokens).
    Returns (translated_text, detected_source_lang, effective_target_lang).
    """
    clean = (text or "").strip()
    if not clean:
        return "", "und", resolve_target_lang("", target_lang)

    effective_target = resolve_target_lang(clean, target_lang)

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": effective_target,
                "dt": "t",
                "q": clean[:4000],
            },
            headers={"User-Agent": "Huginn-Translator/0.1"},
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Ошибка сервиса перевода: HTTP {resp.status_code}")

        data = resp.json()
        segments = data[0] if isinstance(data, list) and data else []
        translated = "".join(
            seg[0] for seg in segments if isinstance(seg, list) and seg and seg[0]
        ).strip()
        detected_src = (
            str(data[2]).strip()
            if isinstance(data, list) and len(data) > 2 and data[2]
            else "auto"
        )

    if not translated:
        raise RuntimeError("Сервис перевода вернул пустой результат")

    return translated, detected_src, effective_target


async def translate_repo_description(
    repo_id: int,
    target_lang: str = "auto",
    force: bool = False,
) -> dict[str, Any]:
    repo = get_repo_by_id(repo_id)
    if not repo:
        raise ValueError(f"Репозиторий #{repo_id} не найден")

    desc = (repo.get("description") or "").strip()
    if not desc:
        return {
            "repo_id": repo_id,
            "target_lang": resolve_target_lang("", target_lang),
            "source_lang": "und",
            "translated_text": "",
            "cached": True,
        }

    effective_target = resolve_target_lang(desc, target_lang)
    existing = (repo.get("translations") or {}).get(effective_target)
    if existing and not force:
        return {
            "repo_id": repo_id,
            "target_lang": effective_target,
            "source_lang": existing["source_lang"],
            "translated_text": existing["translated_text"],
            "cached": True,
        }

    translated, detected_src, effective_target = await translate_text(desc, effective_target)
    save_translation(repo_id, effective_target, detected_src, translated)
    return {
        "repo_id": repo_id,
        "target_lang": effective_target,
        "source_lang": detected_src,
        "translated_text": translated,
        "cached": False,
    }


async def translate_repos_batch(
    repo_ids: list[int],
    target_lang: str = "auto",
    force: bool = False,
) -> dict[str, Any]:
    sem = asyncio.Semaphore(5)
    results: list[dict[str, Any]] = []
    errors: list[str] = []

    async def _one(rid: int) -> None:
        async with sem:
            try:
                res = await translate_repo_description(rid, target_lang=target_lang, force=force)
                results.append(res)
            except Exception as exc:
                errors.append(f"#{rid}: {exc}")

    await asyncio.gather(*[_one(rid) for rid in repo_ids[:60]])
    return {
        "translated": len([r for r in results if r.get("translated_text")]),
        "results": results,
        "errors": errors,
    }

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from .config import is_llm_configured
from .db import get_repo_by_id, save_translation

CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁ]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
JP_RE = re.compile(r"[\u3040-\u30ff]")
KR_RE = re.compile(r"[\uac00-\ud7af]")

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


def detect_lang_heuristic(text: str) -> str:
    """Fast local language detector for routing and fallback APIs."""
    if not text:
        return "en"
    if JP_RE.search(text):
        return "ja"
    if KR_RE.search(text):
        return "ko"
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return "en"
    cyr = len(CYRILLIC_RE.findall(text))
    if cyr / len(letters) >= 0.4:
        return "ru"
    cjk = len(CJK_RE.findall(text))
    if cjk / len(letters) >= 0.35:
        return "zh-CN"
    return "en"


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
    if detect_lang_heuristic(text) == "ru":
        return "en"
    return "ru"


def _flatten_line(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


async def _google_translate_raw(
    client: httpx.AsyncClient, text: str, target_lang: str
) -> tuple[str, str]:
    resp = await client.post(
        "https://translate.googleapis.com/translate_a/single",
        params={
            "client": "gtx",
            "sl": "auto",
            "tl": target_lang,
            "dt": "t",
        },
        data={"q": text},
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Huginn/0.1"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Google Translate HTTP {resp.status_code}")

    data = resp.json()
    segments = data[0] if isinstance(data, list) and data else []
    translated = "".join(
        seg[0] for seg in segments if isinstance(seg, list) and seg and seg[0]
    ).strip()
    detected_src = (
        str(data[2]).strip()
        if isinstance(data, list) and len(data) > 2 and data[2]
        else detect_lang_heuristic(text)
    )
    if not translated:
        raise RuntimeError("Google Translate вернул пустой ответ")
    return translated, detected_src


async def _mymemory_translate_one(
    client: httpx.AsyncClient, text: str, target_lang: str
) -> tuple[str, str]:
    src = detect_lang_heuristic(text)
    if src == target_lang:
        return text, src
    resp = await client.get(
        "https://api.mymemory.translated.net/get",
        params={"q": text[:490], "langpair": f"{src}|{target_lang}"},
        headers={"User-Agent": "Huginn-Translator/0.1"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"MyMemory HTTP {resp.status_code}")
    data = resp.json()
    status = int(data.get("responseStatus") or 200)
    if status != 200:
        raise RuntimeError(f"MyMemory status {status}")
    translated = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if not translated or "MYMEMORY WARNING" in translated.upper():
        raise RuntimeError("Лимит MyMemory исчерпан")
    return translated, src


async def _google_clients5_translate(
    client: httpx.AsyncClient, text: str, target_lang: str
) -> tuple[str, str]:
    resp = await client.get(
        "https://clients5.google.com/translate_a/t",
        params={
            "client": "dict-chrome-ex",
            "sl": "auto",
            "tl": target_lang,
            "q": text[:3000],
        },
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Google clients5 HTTP {resp.status_code}")
    data = resp.json()
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, list) and first:
            translated = str(first[0]).strip()
            src = str(first[1]).strip() if len(first) > 1 else detect_lang_heuristic(text)
            if translated:
                return translated, src
        elif isinstance(first, str) and first.strip():
            return first.strip(), detect_lang_heuristic(text)
    raise RuntimeError("Google clients5 вернул пустой ответ")


def _has_unexpected_cjk(text: str, target_lang: str) -> bool:
    if target_lang in ("zh-CN", "ja", "ko"):
        return False
    return len(CJK_RE.findall(text)) >= 2


async def _llm_translate_one(text: str, target_lang: str) -> tuple[str, str]:
    """Optional fallback to the user's configured local/cloud LLM (Ollama, Gemini, etc.)."""
    from .config import (
        get_gemini_api_key,
        get_gemini_model,
        get_llm_api_key,
        get_llm_base_url,
        get_llm_model,
        get_llm_provider,
        get_ollama_model,
        get_ollama_url,
    )

    lang_name = SUPPORTED_LANGUAGES.get(target_lang, target_lang)
    system_msg = (
        f"You are a strict translator. Translate the user's text into {lang_name} ({target_lang}). "
        f"Output ONLY the translation in {lang_name}. "
        "Do NOT add notes, quotes, or explanations. NEVER switch to Chinese or any other language."
    )
    provider = get_llm_provider()

    async with httpx.AsyncClient(timeout=30.0) as client:
        if provider == "ollama":
            resp = await client.post(
                f"{get_ollama_url()}/api/chat",
                json={
                    "model": get_ollama_model(),
                    "stream": False,
                    "options": {"temperature": 0.1},
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": text},
                    ],
                },
            )
            resp.raise_for_status()
            out = ((resp.json().get("message") or {}).get("content") or "").strip()
        elif provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{get_gemini_model()}:generateContent?key={get_gemini_api_key()}"
            )
            resp = await client.post(
                url,
                json={
                    "system_instruction": {"parts": [{"text": system_msg}]},
                    "contents": [{"role": "user", "parts": [{"text": text}]}],
                    "generationConfig": {"temperature": 0.1},
                },
            )
            resp.raise_for_status()
            parts = ((resp.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            out = "".join(p.get("text", "") for p in parts).strip()
        else:
            headers = {"Content-Type": "application/json"}
            if get_llm_api_key():
                headers["Authorization"] = f"Bearer {get_llm_api_key()}"
            resp = await client.post(
                f"{get_llm_base_url()}/chat/completions",
                headers=headers,
                json={
                    "model": get_llm_model(),
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": text},
                    ],
                },
            )
            resp.raise_for_status()
            out = (
                ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            ).strip()

    if not out or _has_unexpected_cjk(out, target_lang):
        raise RuntimeError("Локальная LLM выдала некорректный язык перевода")
    return out, detect_lang_heuristic(text)


async def translate_text(text: str, target_lang: str = "auto") -> tuple[str, str, str]:
    """
    Translate a single text with automatic fallback chain:
      1) Google Translate (POST)
      2) MyMemory free API
      3) User's configured LLM (if configured)
    """
    clean = _flatten_line(text)
    if not clean:
        return "", "und", resolve_target_lang("", target_lang)

    effective_target = resolve_target_lang(clean, target_lang)
    last_err: Exception | None = None

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            tr, src = await _google_translate_raw(client, clean[:3500], effective_target)
            if not _has_unexpected_cjk(tr, effective_target):
                return tr, src, effective_target
        except Exception as exc:
            last_err = exc

        try:
            tr, src = await _google_clients5_translate(client, clean, effective_target)
            if not _has_unexpected_cjk(tr, effective_target):
                return tr, src, effective_target
        except Exception as exc:
            last_err = exc

        try:
            tr, src = await _mymemory_translate_one(client, clean, effective_target)
            if not _has_unexpected_cjk(tr, effective_target):
                return tr, src, effective_target
        except Exception as exc:
            last_err = exc

    if is_llm_configured():
        try:
            tr, src = await _llm_translate_one(clean, effective_target)
            if tr:
                return tr, src, effective_target
        except Exception as exc:
            last_err = exc

    raise RuntimeError(f"Не удалось перевести ({last_err})")


async def translate_repo_description(
    repo_id: int,
    target_lang: str = "auto",
    force: bool = False,
) -> dict[str, Any]:
    repo = get_repo_by_id(repo_id)
    if not repo:
        raise ValueError(f"Репозиторий #{repo_id} не найден")

    desc = _flatten_line(repo.get("description") or "")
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


def _chunk_items(items: list[tuple[int, str]], max_chars: int = 2400, max_items: int = 12) -> list[list[tuple[int, str]]]:
    chunks: list[list[tuple[int, str]]] = []
    cur: list[tuple[int, str]] = []
    cur_len = 0
    for rid, text in items:
        if cur and (len(cur) >= max_items or cur_len + len(text) + 2 > max_chars):
            chunks.append(cur)
            cur = []
            cur_len = 0
        cur.append((rid, text))
        cur_len += len(text) + 2
    if cur:
        chunks.append(cur)
    return chunks


async def translate_repos_batch(
    repo_ids: list[int],
    target_lang: str = "auto",
    force: bool = False,
) -> dict[str, Any]:
    """
    Translate multiple repos efficiently by batching up to 12 descriptions per single HTTP request
    grouped by target language, avoiding HTTP 429 rate limits, with per-item fallback.
    """
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    to_translate_by_lang: dict[str, list[tuple[int, str]]] = {}

    for rid in repo_ids[:60]:
        repo = get_repo_by_id(rid)
        if not repo:
            continue
        desc = _flatten_line(repo.get("description") or "")
        if not desc:
            continue

        eff_target = resolve_target_lang(desc, target_lang)
        existing = (repo.get("translations") or {}).get(eff_target)
        if existing and not force:
            results.append(
                {
                    "repo_id": rid,
                    "target_lang": eff_target,
                    "source_lang": existing["source_lang"],
                    "translated_text": existing["translated_text"],
                    "cached": True,
                }
            )
            continue

        to_translate_by_lang.setdefault(eff_target, []).append((rid, desc))

    async with httpx.AsyncClient(timeout=20.0) as client:
        for eff_target, items in to_translate_by_lang.items():
            for chunk in _chunk_items(items):
                joined = "\n".join(text for _, text in chunk)
                batch_ok = False
                try:
                    translated_block, _ = await _google_translate_raw(client, joined, eff_target)
                    lines = [ln.strip() for ln in translated_block.splitlines() if ln.strip()]
                    if len(lines) == len(chunk):
                        for (rid, orig_text), tr_line in zip(chunk, lines):
                            src_lang = detect_lang_heuristic(orig_text)
                            save_translation(rid, eff_target, src_lang, tr_line)
                            results.append(
                                {
                                    "repo_id": rid,
                                    "target_lang": eff_target,
                                    "source_lang": src_lang,
                                    "translated_text": tr_line,
                                    "cached": False,
                                }
                            )
                        batch_ok = True
                except Exception:
                    batch_ok = False

                # If batch failed (e.g. 429 or line-count mismatch), fall back gracefully per item
                if not batch_ok:
                    for rid, orig_text in chunk:
                        tr = ""
                        src = detect_lang_heuristic(orig_text)
                        last_item_err: Exception | None = None

                        for fn in (_google_clients5_translate, _mymemory_translate_one):
                            try:
                                cand, cand_src = await fn(client, orig_text, eff_target)
                                if cand and not _has_unexpected_cjk(cand, eff_target):
                                    tr, src = cand, cand_src
                                    break
                            except Exception as exc:
                                last_item_err = exc

                        if not tr and is_llm_configured():
                            try:
                                tr, src = await _llm_translate_one(orig_text, eff_target)
                            except Exception as llm_exc:
                                last_item_err = llm_exc

                        if not tr:
                            msg = (
                                (str(last_item_err).strip() or type(last_item_err).__name__)
                                if last_item_err
                                else "ошибка перевода"
                            )
                            errors.append(f"#{rid}: {msg}")
                            continue

                        save_translation(rid, eff_target, src, tr)
                        results.append(
                            {
                                "repo_id": rid,
                                "target_lang": eff_target,
                                "source_lang": src,
                                "translated_text": tr,
                                "cached": False,
                            }
                        )
                        await asyncio.sleep(0.15)

                await asyncio.sleep(0.35)

    return {
        "translated": len([r for r in results if r.get("translated_text")]),
        "results": results,
        "errors": errors,
    }

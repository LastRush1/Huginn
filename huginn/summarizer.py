from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .config import (
    get_gemini_api_key,
    get_gemini_model,
    get_llm_api_key,
    get_llm_base_url,
    get_llm_model,
    get_llm_provider,
    get_ollama_model,
    get_ollama_url,
    get_user_hardware,
    is_llm_configured,
)
from .db import (
    get_repo_by_id,
    get_topic,
    get_topic_briefing,
    list_repos,
    save_summary,
    save_topic_briefing,
)
from .github_radar import fetch_readme

SYSTEM_PROMPT = (
    "Ты — технический редактор дайджеста Huginn. Твоя задача — разобрать open-source "
    "репозиторий с GitHub и сделать краткую, честную и практичную новостную выжимку на русском языке. "
    "Без воды и маркетинговых клише. Отвечай строго валидным JSON без лишнего текста."
)

USER_PROMPT_TEMPLATE = """Проанализируй GitHub-репозиторий и верни JSON со следующими полями:
- "headline": короткий новостной заголовок на русском (до 80 символов)
- "what_is_it": что это за проект (1-2 понятных предложения)
- "where_useful": где и кому это полезно, конкретные сценарии применения (2-3 предложения)
- "whats_interesting": что интересного под капотом, главная фишка или отличие от аналогов (2-3 предложения)
- "how_to_use": как установить и начать использовать, кратко и по делу (2-4 предложения)
- "install_cmd": одна главная команда установки или запуска (например "pip install ..." или "git clone ..."), без комментариев
- "requirements": коротко о требованиях (например "Python 3.10+, GPU 8GB+" или "Node.js 20, только CPU")
- "tags": массив из 2-4 коротких тегов на русском или английском
{hardware_instruction}

Метаданные репозитория:
- Название: {full_name}
- Описание: {description}
- Язык: {language}
- Лицензия: {license_name}
- Звёзд: {stars} (скорость: ~{stars_per_day}/день)
- Топики GitHub: {topics}

Фрагмент README.md:
{readme}
"""


def _extract_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    # Strip markdown ```json ... ``` fences if present
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]

    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("LLM вернула не JSON-объект")

    tags = data.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif not isinstance(tags, list):
        tags = []

    hw_fit = str(data.get("hardware_fit") or "").strip().lower()
    if hw_fit not in ("fits", "tight", "cloud_only"):
        hw_fit = ""

    return {
        "headline": str(data.get("headline") or "").strip(),
        "what_is_it": str(data.get("what_is_it") or "").strip(),
        "where_useful": str(data.get("where_useful") or "").strip(),
        "whats_interesting": str(data.get("whats_interesting") or "").strip(),
        "how_to_use": str(data.get("how_to_use") or "").strip(),
        "install_cmd": str(data.get("install_cmd") or "").strip(),
        "requirements": str(data.get("requirements") or "").strip(),
        "hardware_fit": hw_fit,
        "hardware_note": str(data.get("hardware_note") or "").strip(),
        "tags": [str(t).strip() for t in tags[:5] if str(t).strip()],
    }


async def _call_gemini(prompt: str) -> tuple[str, str]:
    api_key = get_gemini_api_key()
    model = get_gemini_model()
    if not api_key:
        raise RuntimeError("Не задан GEMINI_API_KEY. Добавьте ключ в Настройках.")

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
        },
    }

    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, json=payload)
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini API HTTP {resp.status_code}: {resp.text[:240]}")
        data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini вернула пустой ответ")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    return text, f"gemini/{model}"


async def _call_openai_compatible(prompt: str) -> tuple[str, str]:
    base_url = get_llm_base_url()
    api_key = get_llm_api_key()
    model = get_llm_model()

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if "openrouter.ai" in base_url:
        headers["HTTP-Referer"] = "https://github.com/LastRush1/Huginn"
        headers["X-Title"] = "Huginn"

    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        if resp.status_code != 200:
            raise RuntimeError(f"LLM API HTTP {resp.status_code}: {resp.text[:240]}")
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("LLM вернула пустой ответ")
    text = (choices[0].get("message") or {}).get("content") or ""
    return text, f"openai/{model}"


async def _call_ollama(prompt: str) -> tuple[str, str]:
    base_url = get_ollama_url()
    model = get_ollama_model()
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.3},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(f"{base_url}/api/chat", json=payload)
        if resp.status_code != 200:
            raise RuntimeError(f"Ollama HTTP {resp.status_code}: {resp.text[:240]}")
        data = resp.json()

    text = (data.get("message") or {}).get("content") or ""
    return text, f"ollama/{model}"


async def summarize_repo(repo_id: int, force: bool = False) -> dict[str, Any]:
    repo = get_repo_by_id(repo_id)
    if not repo:
        raise ValueError(f"Репозиторий #{repo_id} не найден")

    if repo.get("summary") and not force:
        return repo

    if not is_llm_configured():
        raise RuntimeError(
            "LLM не настроена. Откройте «Настройки» и выберите провайдера "
            "(Gemini, OpenRouter/Groq или локальную Ollama)."
        )

    readme = await fetch_readme(repo["full_name"])
    user_hw = get_user_hardware()
    if user_hw:
        hardware_instruction = (
            f'- "hardware_fit": оцени, запустится ли проект на ПК пользователя ({user_hw}): '
            'одно из значений "fits" (пойдёт локально), "tight" (впритык / нужна квантизация), "cloud_only" (нужен мощный сервер или облачный API)\n'
            '- "hardware_note": 1 короткая фраза почему (до 60 символов)'
        )
    else:
        hardware_instruction = ""

    prompt = USER_PROMPT_TEMPLATE.format(
        full_name=repo["full_name"],
        description=repo.get("description") or "Нет описания",
        language=repo.get("language") or "Не указан",
        license_name=repo.get("license_name") or "Не указана",
        stars=repo.get("stars", 0),
        stars_per_day=repo.get("stars_per_day", 0),
        topics=", ".join(repo.get("topics") or []) or "нет",
        readme=readme or "(README недоступен — опирайся на метаданные)",
        hardware_instruction=hardware_instruction,
    )

    provider = get_llm_provider()
    if provider == "gemini":
        raw_text, model_label = await _call_gemini(prompt)
    elif provider == "ollama":
        raw_text, model_label = await _call_ollama(prompt)
    else:
        raw_text, model_label = await _call_openai_compatible(prompt)

    parsed = _extract_json(raw_text)
    if not parsed["headline"]:
        parsed["headline"] = repo["name"]
    if not parsed["install_cmd"]:
        parsed["install_cmd"] = f"git clone {repo['html_url']}.git"

    save_summary(repo_id, parsed, model_label)
    updated = get_repo_by_id(repo_id)
    assert updated is not None
    return updated


async def list_ollama_models() -> list[str]:
    """Helper for UI: fetch installed local models from Ollama if running."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{get_ollama_url()}/api/tags")
            if resp.status_code != 200:
                return []
            models = resp.json().get("models") or []
            return [m.get("name", "") for m in models if m.get("name")]
    except Exception:
        return []


async def compare_repos_with_ai(repo_ids: list[int]) -> dict[str, Any]:
    """Generate a concise side-by-side Russian comparison verdict for 2-4 repos."""
    repos = [r for rid in repo_ids[:4] if (r := get_repo_by_id(rid))]
    if len(repos) < 2:
        raise ValueError("Выберите минимум 2 репозитория для сравнения")
    if not is_llm_configured():
        raise RuntimeError("LLM не настроена. Выберите провайдера в Настройках.")

    blocks = []
    for r in repos:
        s = r.get("summary") or {}
        blocks.append(
            f"- {r['full_name']} | ★ {r['stars']} (~{r['stars_per_day']}/д) | "
            f"Язык: {r.get('language') or '—'} | Лицензия: {r.get('license_name') or '—'}\n"
            f"  Описание: {s.get('what_is_it') or r.get('description') or 'нет'}\n"
            f"  Фишка: {s.get('whats_interesting') or '—'}\n"
            f"  Требования: {s.get('requirements') or '—'}"
        )

    prompt = (
        "Сравни следующие GitHub-репозитории бок о бок на русском языке. Верни строго JSON с полями:\n"
        '- "verdict": короткий общий вывод (2-3 предложения), в чём главное отличие\n'
        '- "recommendations": массив объектов {"repo": "owner/name", "best_for": "кому лучше всего подойдёт", "pros": "главный плюс", "cons": "главный минус/ограничение"}\n\n'
        "Репозитории:\n" + "\n\n".join(blocks)
    )

    provider = get_llm_provider()
    if provider == "gemini":
        raw_text, model_label = await _call_gemini(prompt)
    elif provider == "ollama":
        raw_text, model_label = await _call_ollama(prompt)
    else:
        raw_text, model_label = await _call_openai_compatible(prompt)

    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        s_idx, e_idx = text.find("{"), text.rfind("}")
        if s_idx != -1 and e_idx > s_idx:
            text = text[s_idx : e_idx + 1]
    data = json.loads(text)
    return {
        "verdict": str(data.get("verdict") or "").strip(),
        "recommendations": data.get("recommendations") or [],
        "model": model_label,
    }


async def generate_topic_briefing(
    topic_slug: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Generate an editorial 'morning newspaper' briefing for a topic (or all topics)."""
    cached = get_topic_briefing(topic_slug)
    if cached and not force:
        return cached

    if not is_llm_configured():
        raise RuntimeError("LLM не настроена. Выберите провайдера в Настройках.")

    repos = list_repos(topic_slug=topic_slug or None, sort="momentum", limit=10)
    if not repos:
        raise ValueError("Нет проектов в этом разделе. Сначала запустите радар.")

    topic_obj = get_topic(topic_slug) if topic_slug else None
    section_title = topic_obj["name"] if topic_obj else "Все рубрики"

    lines = []
    for r in repos:
        s = r.get("summary") or {}
        desc = s.get("what_is_it") or r.get("description") or ""
        lines.append(
            f"- {r['full_name']} ({r['html_url']}) | ★ {r['stars']} (~{r['stars_per_day']}/д) | "
            f"{r.get('language') or '—'}: {desc[:220]}"
        )

    prompt = (
        f'Ты редактор технологического дайджеста Huginn. Составь короткую "утреннюю сводку" '
        f'по разделу «{section_title}» на русском языке. Верни строго JSON:\n'
        '- "overview": 3-4 предложения о главных трендах и заметных сдвигах среди этих проектов\n'
        '- "picks": массив из 3 лучших проектов {"repo": "owner/name", "url": "https://...", "reason": "1-2 предложения почему стоит посмотреть"}\n'
        '- "watch_out": 1 короткое предложение на что обратить внимание или чего остерегаться\n\n'
        "Топ проектов раздела:\n" + "\n".join(lines)
    )

    provider = get_llm_provider()
    if provider == "gemini":
        raw_text, model_label = await _call_gemini(prompt)
    elif provider == "ollama":
        raw_text, model_label = await _call_ollama(prompt)
    else:
        raw_text, model_label = await _call_openai_compatible(prompt)

    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        s_idx, e_idx = text.find("{"), text.rfind("}")
        if s_idx != -1 and e_idx > s_idx:
            text = text[s_idx : e_idx + 1]
    data = json.loads(text)

    return save_topic_briefing(
        topic_slug or "__all__",
        title=f"Сводка: {section_title}",
        overview=str(data.get("overview") or "").strip(),
        picks=data.get("picks") if isinstance(data.get("picks"), list) else [],
        watch_out=str(data.get("watch_out") or "").strip(),
        model_name=model_label,
    )

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from .config import get_scan_interval_hours, is_telegram_configured
from .db import list_repos, utcnow_iso
from .feeds import send_telegram_digest
from .github_radar import purge_noise_repos, scan_all_topics

_scheduler_task: asyncio.Task[Any] | None = None
_last_auto_scan_at: str = ""
_last_auto_scan_result: dict[str, Any] | None = None


def get_scheduler_status() -> dict[str, Any]:
    return {
        "enabled": get_scan_interval_hours() > 0,
        "interval_hours": get_scan_interval_hours(),
        "last_auto_scan_at": _last_auto_scan_at,
        "last_result": _last_auto_scan_result,
    }


async def _loop() -> None:
    global _last_auto_scan_at, _last_auto_scan_result
    # Wait briefly after startup before first check
    await asyncio.sleep(30)
    last_run_ts: float | None = None

    while True:
        try:
            interval_h = get_scan_interval_hours()
            if interval_h > 0:
                now_ts = datetime.now(timezone.utc).timestamp()
                if last_run_ts is not None and (now_ts - last_run_ts) >= interval_h * 3600:
                    res = await scan_all_topics()
                    purge_noise_repos()
                    _last_auto_scan_at = utcnow_iso()
                    _last_auto_scan_result = {
                        "added": res.get("added", 0),
                        "updated": res.get("updated", 0),
                    }
                    last_run_ts = now_ts

                    if is_telegram_configured() and (res.get("added", 0) > 0):
                        top_weekly = list_repos(lens="weekly", sort="momentum", limit=6)
                        if top_weekly:
                            try:
                                await send_telegram_digest(
                                    top_weekly, title="Huginn — Автодайджест"
                                )
                            except Exception:
                                pass
                elif last_run_ts is None:
                    # Initialize baseline timer to startup time so restart doesn't immediately burn quota
                    last_run_ts = now_ts
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

        await asyncio.sleep(900)  # check every 15 minutes


def start_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_loop())


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
    _scheduler_task = None

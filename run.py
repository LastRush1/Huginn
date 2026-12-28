from __future__ import annotations

import sys
import uvicorn

from huginn.config import DATA_DIR, get_host, get_port


def _configure_windowless_io() -> bool:
    """When launched via pythonw.exe (autostart), stdout/stderr are None."""
    windowless = sys.stdout is None or sys.stderr is None
    if windowless:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = open(DATA_DIR / "huginn.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file
    return windowless


def main() -> None:
    windowless = _configure_windowless_io()
    host = get_host()
    port = get_port()
    print(f"Huginn запущен: http://{host}:{port}")
    uvicorn.run(
        "huginn.app:app",
        host=host,
        port=port,
        reload=False,
        use_colors=not windowless,
    )


if __name__ == "__main__":
    main()

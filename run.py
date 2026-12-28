from __future__ import annotations

import uvicorn

from huginn.config import get_host, get_port


def main() -> None:
    host = get_host()
    port = get_port()
    print(f"Huginn запущен: http://{host}:{port}")
    uvicorn.run("huginn.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()

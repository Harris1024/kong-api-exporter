from __future__ import annotations

import uvicorn

from .app import create_app
from .config import AppConfig


def run() -> None:
    config = AppConfig.from_env()
    app = create_app(config)
    uvicorn.run(app, host=config.listen_host, port=config.listen_port)


if __name__ == "__main__":
    run()

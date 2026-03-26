from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, cast

from fastapi import FastAPI, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from pythonjsonlogger import jsonlogger

from .collector import KongResourceCollector
from .config import AppConfig
from .kong_client import KongClient
from .snapshot import SnapshotService


def create_app(config: AppConfig) -> FastAPI:
    # Configure JSON structured logging
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, config.log_level.upper(), logging.INFO))

    # Remove default handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Add JSON formatter handler
    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s %(module)s %(lineno)d"
    )
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)

    app = FastAPI(title="kong-api-exporter", version="1.0.0")
    client = KongClient(config)
    snapshot_service = SnapshotService(config, client)
    registry = CollectorRegistry(auto_describe=True)
    collector = KongResourceCollector(config, snapshot_service)
    registry.register(cast(Any, collector))
    app.state.started_at = datetime.now(timezone.utc)
    app.state.snapshot_service = snapshot_service
    app.state.registry = registry

    @app.on_event("startup")
    async def _startup() -> None:
        snapshot_service.start()

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        snapshot_service.stop()

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(response: Response) -> dict[str, str]:
        if snapshot_service.is_ready():
            return {"status": "ready"}
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not-ready"}

    @app.get("/metrics")
    async def metrics() -> Response:
        data = generate_latest(registry)
        return Response(content=data, media_type=CONTENT_TYPE_LATEST)

    if config.enable_debug_snapshot_endpoint:
        @app.get("/debug/snapshot")
        async def debug_snapshot(response: Response) -> dict[str, Any]:
            snapshot = snapshot_service.get_debug_snapshot()
            if snapshot is None:
                response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
                return {"status": "not-ready"}
            return snapshot

    return app

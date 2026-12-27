"""Read-only HTTP interface for a monitoring snapshot."""

import os

from fastapi import FastAPI

from queuewatch.monitor import LocalSnapshot, MonitoringSource
from queuewatch.snapshot_file import load_snapshot


def create_app(source: MonitoringSource | None = None) -> FastAPI:
    app = FastAPI(title="QueueWatch")
    monitor = source if source is not None else LocalSnapshot()

    @app.get("/workers")
    def workers():
        return monitor.workers()

    @app.get("/queues")
    def queues():
        return monitor.queues()

    return app


snapshot_path = os.environ.get("QUEUEWATCH_SNAPSHOT")
app = create_app(load_snapshot(snapshot_path) if snapshot_path else None)

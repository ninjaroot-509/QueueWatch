"""Read-only HTTP interface for a monitoring snapshot."""

import os
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query

from queuewatch.monitor import LocalSnapshot, MonitoringSource
from queuewatch.snapshot_file import load_snapshot


def create_app(source: MonitoringSource | None = None) -> FastAPI:
    app = FastAPI(title="QueueWatch")
    monitor = source if source is not None else LocalSnapshot()

    @app.get("/workers")
    def workers():
        return [{"name": w.name, "status": w.status, "queues": w.queues} for w in monitor.workers()]

    @app.get("/heartbeats")
    def heartbeats(stale_after_seconds: int = Query(default=60, gt=0)):
        now = datetime.now(timezone.utc)
        result = []
        for worker in monitor.workers():
            heartbeat = worker.last_heartbeat
            if heartbeat is None:
                state = "unknown"
            else:
                age = (now - heartbeat).total_seconds()
                state = "future" if age < 0 else "stale" if age > stale_after_seconds else "fresh"
            result.append({"worker": worker.name, "last_heartbeat": heartbeat, "state": state})
        return result

    @app.get("/queues")
    def queues():
        return monitor.queues()

    @app.get("/events")
    def events():
        read_events = getattr(monitor, "events", None)
        if not callable(read_events):
            raise HTTPException(status_code=501, detail="Monitoring source does not provide events")
        return read_events()

    return app


snapshot_path = os.environ.get("QUEUEWATCH_SNAPSHOT")
app = create_app(load_snapshot(snapshot_path) if snapshot_path else None)

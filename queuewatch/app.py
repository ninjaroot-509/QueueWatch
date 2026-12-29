"""Read-only HTTP interface for a monitoring snapshot."""

import os
import json
from datetime import datetime, timezone
from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Query
from redis.exceptions import RedisError

from queuewatch.monitor import LocalSnapshot, MonitoringSource
from queuewatch.snapshot_file import load_snapshot
from queuewatch.redis_source import RedisQueueSource


def create_app(source: MonitoringSource | None = None, *, clock: Callable[[], datetime] | None = None) -> FastAPI:
    app = FastAPI(title="QueueWatch")
    monitor = source if source is not None else LocalSnapshot()

    @app.get("/workers")
    def workers():
        return [{"name": w.name, "status": w.status, "queues": w.queues} for w in read_workers()]

    def read_workers():
        try:
            return monitor.workers()
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide workers") from None

    @app.get("/heartbeats")
    def heartbeats(stale_after_seconds: int = Query(default=60, gt=0)):
        now = clock() if clock is not None else datetime.now(timezone.utc)
        result = []
        for worker in read_workers():
            heartbeat = worker.last_heartbeat
            if heartbeat is None:
                state = "unknown"
            else:
                age = (now - heartbeat).total_seconds()
                state = "future" if age < 0 else "stale" if age > stale_after_seconds else "fresh"
            # Availability is an inference from the supplied snapshot, not a live probe.
            if worker.status.lower() == "offline" or state == "stale":
                availability = "offline"
            elif worker.status.lower() == "online" and state == "fresh":
                availability = "online"
            else:
                availability = "unknown"
            result.append({"worker": worker.name, "last_heartbeat": heartbeat, "state": state,
                           "availability": availability})
        return result

    @app.get("/queues")
    def queues():
        try:
            return monitor.queues()
        except RedisError:
            raise HTTPException(status_code=503, detail="Queue source unavailable") from None

    @app.get("/events")
    def events():
        read_events = getattr(monitor, "events", None)
        if not callable(read_events):
            raise HTTPException(status_code=501, detail="Monitoring source does not provide events")
        return read_events()

    return app


snapshot_path = os.environ.get("QUEUEWATCH_SNAPSHOT")
redis_url = os.environ.get("QUEUEWATCH_REDIS_URL")
redis_keys = os.environ.get("QUEUEWATCH_REDIS_KEYS")
if snapshot_path and (redis_url is not None or redis_keys is not None):
    raise ValueError("Snapshot and Redis sources cannot be configured together")
if redis_url is not None or redis_keys is not None:
    if not redis_url or redis_keys is None:
        raise ValueError("QUEUEWATCH_REDIS_URL and QUEUEWATCH_REDIS_KEYS are both required")
    keys = json.loads(redis_keys)
    if not isinstance(keys, list):
        raise ValueError("QUEUEWATCH_REDIS_KEYS must be a JSON array")
    source = RedisQueueSource(redis_url, keys)
else:
    source = load_snapshot(snapshot_path) if snapshot_path else None
app = create_app(source)

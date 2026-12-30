"""Read-only HTTP interface for a monitoring snapshot."""

import os
import json
from datetime import datetime, timezone
from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Query
from redis.exceptions import RedisError

from queuewatch.monitor import LocalSnapshot, MonitoringSource, queue_worker_diagnostics
from queuewatch.snapshot_file import load_snapshot
from queuewatch.redis_source import RedisQueueSource


def create_app(source: MonitoringSource | None = None, *, clock: Callable[[], datetime] | None = None,
               queue_thresholds: dict[str, int] | None = None) -> FastAPI:
    app = FastAPI(title="QueueWatch")
    monitor = source if source is not None else LocalSnapshot()
    thresholds = dict(queue_thresholds) if queue_thresholds is not None else {}
    if any(not isinstance(name, str) or not name or type(limit) is not int or limit < 0
           for name, limit in thresholds.items()):
        raise ValueError("Queue thresholds must map non-empty names to non-negative integers")

    @app.get("/workers")
    def workers():
        return [{"name": w.name, "status": w.status, "queues": w.queues} for w in read_workers()]

    def read_workers():
        try:
            return monitor.workers()
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide workers") from None
        except RedisError:
            raise HTTPException(status_code=503, detail="Worker source unavailable") from None

    @app.get("/heartbeats")
    def heartbeats(stale_after_seconds: int = Query(default=60, gt=0)):
        now = clock() if clock is not None else datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        result = []
        for worker in read_workers():
            heartbeat = worker.last_heartbeat
            if heartbeat is None:
                state = "unknown"
            else:
                age = (now.astimezone(timezone.utc) - heartbeat.astimezone(timezone.utc)).total_seconds()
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
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide queues") from None
        except RedisError:
            raise HTTPException(status_code=503, detail="Queue source unavailable") from None

    @app.get("/queue-alerts")
    def queue_alerts():
        if not thresholds:
            return []
        try:
            depths = {queue.name: queue.depth for queue in monitor.queues()}
        except (RedisError, NotImplementedError):
            depths = {}
        return [{"queue": name, "threshold": limit, "depth": depths.get(name),
                 "state": "unknown" if name not in depths else
                          "alert" if depths[name] >= limit else "normal"}
                for name, limit in thresholds.items()]

    @app.get("/queue-worker-diagnostics")
    def queue_worker_diagnostics_route():
        try:
            queue_data = monitor.queues()
        except (RedisError, NotImplementedError):
            raise HTTPException(status_code=503, detail="Queue source unavailable") from None
        try:
            worker_data = monitor.workers()
        except (NotImplementedError, RedisError):
            worker_data = None
        return queue_worker_diagnostics(queue_data, worker_data)

    @app.get("/wait-times")
    def wait_times():
        read = getattr(monitor, "waits", None)
        if not callable(read):
            raise HTTPException(status_code=501, detail="Monitoring source does not provide wait observations")
        try:
            observations = read()
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide wait observations") from None
        if observations is None:
            return {"available": False, "observations": [], "summary": []}
        rows, grouped = [], {}
        for item in observations:
            seconds = (item.started_at.astimezone(timezone.utc) - item.enqueued_at.astimezone(timezone.utc)).total_seconds()
            rows.append({"task_id": item.task_id, "queue": item.queue, "enqueued_at": item.enqueued_at,
                         "started_at": item.started_at, "wait_seconds": seconds})
            grouped.setdefault(item.queue, []).append(seconds)
        return {"available": True, "observations": rows,
                "summary": [{"queue": queue, "count": len(values), "mean_wait_seconds": sum(values) / len(values),
                             "max_wait_seconds": max(values)}
                            for queue, values in grouped.items()]}

    @app.get("/events")
    def events():
        read_events = getattr(monitor, "events", None)
        if not callable(read_events):
            raise HTTPException(status_code=501, detail="Monitoring source does not provide events")
        try:
            return read_events()
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide events") from None

    @app.get("/scheduled")
    def scheduled():
        read_scheduled = getattr(monitor, "scheduled", None)
        if not callable(read_scheduled):
            raise HTTPException(status_code=501, detail="Monitoring source does not provide scheduled tasks")
        try:
            return read_scheduled()
        except NotImplementedError:
            raise HTTPException(status_code=501, detail="Monitoring source does not provide scheduled tasks") from None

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
raw_thresholds = os.environ.get("QUEUEWATCH_QUEUE_THRESHOLDS")
thresholds = json.loads(raw_thresholds) if raw_thresholds is not None else {}
if not isinstance(thresholds, dict):
    raise ValueError("QUEUEWATCH_QUEUE_THRESHOLDS must be a JSON object")
app = create_app(source, queue_thresholds=thresholds)

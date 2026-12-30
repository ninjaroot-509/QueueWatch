"""Read-only snapshots supplied by a local monitoring source."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol


@dataclass(frozen=True)
class Worker:
    name: str
    status: str
    queues: tuple[str, ...]
    last_heartbeat: datetime | None = None

    def __post_init__(self):
        if self.last_heartbeat is not None and self.last_heartbeat.utcoffset() is None:
            raise ValueError("last_heartbeat must include a timezone")


@dataclass(frozen=True)
class Queue:
    name: str
    depth: int


def queue_worker_diagnostics(queues: tuple[Queue, ...], workers: tuple[Worker, ...] | None):
    """Compare declared worker status with queue depths, without contacting a broker."""
    online, uncertain = set(), set()
    for worker in workers or ():
        status = worker.status.lower()
        if status == "online":
            online.update(worker.queues)
        elif status != "offline":
            uncertain.update(worker.queues)
    return [
        {"queue": queue.name, "depth": queue.depth,
         "state": "empty" if queue.depth == 0 else
                  "unknown" if workers is None else
                  "served" if queue.name in online else
                  "unknown" if queue.name in uncertain else "unserved"}
        for queue in queues
    ]


@dataclass(frozen=True)
class TaskEvent:
    task_id: str
    state: Literal["failure", "retry"]
    occurred_at: datetime
    queue: str
    worker: str


@dataclass(frozen=True)
class ScheduledTask:
    task_id: str
    name: str
    queue: str
    eta: datetime

    def __post_init__(self):
        if self.eta.utcoffset() is None:
            raise ValueError("eta must include a timezone")


@dataclass(frozen=True)
class WaitObservation:
    task_id: str
    queue: str
    enqueued_at: datetime
    started_at: datetime

    def __post_init__(self):
        if self.enqueued_at.utcoffset() is None or self.started_at.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        if self.started_at.astimezone(timezone.utc) < self.enqueued_at.astimezone(timezone.utc):
            raise ValueError("started_at must not precede enqueued_at")


class MonitoringSource(Protocol):
    def workers(self) -> tuple[Worker, ...]: ...
    def queues(self) -> tuple[Queue, ...]: ...


@dataclass(frozen=True)
class LocalSnapshot:
    """An immutable, in-memory snapshot; it has no broker connection."""

    worker_data: tuple[Worker, ...] = ()
    queue_data: tuple[Queue, ...] = ()
    event_data: tuple[TaskEvent, ...] = ()
    scheduled_data: tuple[ScheduledTask, ...] = ()
    wait_data: tuple[WaitObservation, ...] | None = None

    def workers(self) -> tuple[Worker, ...]:
        return self.worker_data

    def queues(self) -> tuple[Queue, ...]:
        return self.queue_data

    def events(self) -> tuple[TaskEvent, ...]:
        return self.event_data

    def scheduled(self) -> tuple[ScheduledTask, ...]:
        return self.scheduled_data

    def waits(self):
        return self.wait_data

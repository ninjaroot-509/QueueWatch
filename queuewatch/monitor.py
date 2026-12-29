"""Read-only snapshots supplied by a local monitoring source."""

from dataclasses import dataclass
from datetime import datetime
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

    def workers(self) -> tuple[Worker, ...]:
        return self.worker_data

    def queues(self) -> tuple[Queue, ...]:
        return self.queue_data

    def events(self) -> tuple[TaskEvent, ...]:
        return self.event_data

    def scheduled(self) -> tuple[ScheduledTask, ...]:
        return self.scheduled_data

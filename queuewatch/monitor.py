"""Read-only snapshots supplied by a local monitoring source."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Worker:
    name: str
    status: str
    queues: tuple[str, ...]


@dataclass(frozen=True)
class Queue:
    name: str
    depth: int


class MonitoringSource(Protocol):
    def workers(self) -> tuple[Worker, ...]: ...
    def queues(self) -> tuple[Queue, ...]: ...


@dataclass(frozen=True)
class LocalSnapshot:
    """An immutable, in-memory snapshot; it has no broker connection."""

    worker_data: tuple[Worker, ...] = ()
    queue_data: tuple[Queue, ...] = ()

    def workers(self) -> tuple[Worker, ...]:
        return self.worker_data

    def queues(self) -> tuple[Queue, ...]:
        return self.queue_data

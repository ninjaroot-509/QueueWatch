"""Load a validated snapshot without modifying the source file."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from queuewatch.monitor import LocalSnapshot, Queue, Worker


class WorkerRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1)
    status: str = Field(min_length=1)
    queues: list[str]


class QueueRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1)
    depth: int = Field(ge=0)


class SnapshotRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workers: list[WorkerRecord]
    queues: list[QueueRecord]


def load_snapshot(path: str | Path) -> LocalSnapshot:
    data = SnapshotRecord.model_validate_json(Path(path).read_bytes())
    return LocalSnapshot(
        worker_data=tuple(Worker(w.name, w.status, tuple(w.queues)) for w in data.workers),
        queue_data=tuple(Queue(q.name, q.depth) for q in data.queues),
    )

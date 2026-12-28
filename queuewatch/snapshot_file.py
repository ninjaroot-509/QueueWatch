"""Load a validated snapshot without modifying the source file."""

from pathlib import Path
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from queuewatch.monitor import LocalSnapshot, Queue, Worker


class WorkerRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1)
    status: str = Field(min_length=1)
    queues: list[Annotated[str, Field(min_length=1)]]
    last_heartbeat: AwareDatetime | None = None


class QueueRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1)
    depth: int = Field(ge=0)


class SnapshotRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workers: list[WorkerRecord]
    queues: list[QueueRecord]

    @model_validator(mode="after")
    def unique_names(self):
        for kind, records in (("worker", self.workers), ("queue", self.queues)):
            names = [record.name for record in records]
            if len(names) != len(set(names)):
                raise ValueError(f"duplicate {kind} names")
        return self


def load_snapshot(path: str | Path) -> LocalSnapshot:
    data = SnapshotRecord.model_validate_json(Path(path).read_bytes())
    return LocalSnapshot(
        worker_data=tuple(Worker(w.name, w.status, tuple(w.queues), w.last_heartbeat) for w in data.workers),
        queue_data=tuple(Queue(q.name, q.depth) for q in data.queues),
    )

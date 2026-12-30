"""Load a validated snapshot without modifying the source file."""

from pathlib import Path
from datetime import timezone
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from queuewatch.monitor import LocalSnapshot, Queue, ScheduledTask, TaskEvent, Worker, WaitObservation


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


class TaskEventRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task_id: str = Field(min_length=1)
    state: Literal["failure", "retry"]
    occurred_at: AwareDatetime
    queue: str = Field(min_length=1)
    worker: str = Field(min_length=1)


class ScheduledTaskRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    queue: str = Field(min_length=1)
    eta: AwareDatetime


class WaitRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    task_id: str = Field(min_length=1)
    queue: str = Field(min_length=1)
    enqueued_at: AwareDatetime
    started_at: AwareDatetime

    @model_validator(mode="after")
    def chronological(self):
        if self.started_at.astimezone(timezone.utc) < self.enqueued_at.astimezone(timezone.utc):
            raise ValueError("started_at must not precede enqueued_at")
        return self


class SnapshotRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workers: list[WorkerRecord]
    queues: list[QueueRecord]
    events: list[TaskEventRecord] = Field(default_factory=list)
    scheduled: list[ScheduledTaskRecord] = Field(default_factory=list)
    waits: list[WaitRecord] | None = None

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
        event_data=tuple(TaskEvent(e.task_id, e.state, e.occurred_at, e.queue, e.worker)
                         for e in data.events),
        scheduled_data=tuple(ScheduledTask(s.task_id, s.name, s.queue, s.eta) for s in data.scheduled),
        wait_data=None if data.waits is None else tuple(WaitObservation(w.task_id, w.queue, w.enqueued_at, w.started_at) for w in data.waits),
    )

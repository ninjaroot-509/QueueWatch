"""Read-only HTTP interface for a monitoring snapshot."""

from fastapi import FastAPI

from queuewatch.monitor import LocalSnapshot, MonitoringSource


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


app = create_app()

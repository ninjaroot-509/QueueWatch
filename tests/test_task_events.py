import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from queuewatch.app import create_app
from queuewatch.snapshot_file import load_snapshot


class TaskEventsTest(unittest.TestCase):
    def test_snapshot_events_are_read_only_and_old_snapshots_still_work(self):
        events = [
            {"task_id": "task-1", "state": "retry", "occurred_at": "2026-01-01T12:00:00Z", "queue": "mail", "worker": "worker-a"},
            {"task_id": "task-1", "state": "failure", "occurred_at": "2026-01-01T12:01:00Z", "queue": "mail", "worker": "worker-a"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            payload = {"workers": [], "queues": [], "events": events}
            path.write_text(json.dumps(payload), encoding="utf-8")
            before = path.read_bytes()
            with TestClient(create_app(load_snapshot(path))) as client:
                response = client.get("/events")
                self.assertEqual(response.status_code, 200)
                returned = response.json()
                for actual, expected in zip(returned, events, strict=True):
                    self.assertEqual(datetime.fromisoformat(actual.pop("occurred_at")),
                                     datetime.fromisoformat(expected["occurred_at"]))
                    self.assertEqual(actual, {k: v for k, v in expected.items() if k != "occurred_at"})
                for method in ("post", "put", "patch", "delete"):
                    self.assertEqual(getattr(client, method)("/events").status_code, 405)
            self.assertEqual(path.read_bytes(), before)
            path.write_text('{"workers": [], "queues": []}', encoding="utf-8")
            with TestClient(create_app(load_snapshot(path))) as client:
                self.assertEqual(client.get("/events").json(), [])

    def test_invalid_events_are_rejected(self):
        event = {"task_id": "id", "state": "retry", "occurred_at": "2026-01-01T12:00:00Z", "queue": "q", "worker": "w"}
        cases = [{**event, "state": "success"}, {**event, "task_id": ""},
                 {**event, "occurred_at": "2026-01-01T12:00:00"},
                 {**event, "queue": ""}, {**event, "extra": 1}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for item in cases:
                with self.subTest(item=item):
                    path.write_text(json.dumps({"workers": [], "queues": [], "events": [item]}))
                    with self.assertRaises(ValidationError):
                        load_snapshot(path)

    def test_old_custom_source_reports_unsupported_events(self):
        class Source:
            def workers(self): return ()
            def queues(self): return ()

        with TestClient(create_app(Source())) as client:
            self.assertEqual(client.get("/workers").json(), [])
            self.assertEqual(client.get("/events").status_code, 501)

    def test_source_can_explicitly_report_unsupported_events(self):
        class Source:
            def events(self): raise NotImplementedError

        with TestClient(create_app(Source())) as client:
            response = client.get("/events")
            self.assertEqual(response.status_code, 501)
            self.assertEqual(response.json()["detail"], "Monitoring source does not provide events")

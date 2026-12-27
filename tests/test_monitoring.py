import unittest

from fastapi.testclient import TestClient

from queuewatch.app import create_app
from queuewatch.monitor import LocalSnapshot, Queue, Worker


class MonitoringTest(unittest.TestCase):
    def setUp(self):
        self.snapshot = LocalSnapshot(
            worker_data=(Worker("worker-a", "online", ("default", "emails")),
                         Worker("worker-b", "offline", ("default",))),
            queue_data=(Queue("default", 3), Queue("emails", 0)),
        )
        self.client = TestClient(create_app(self.snapshot))
        self.addCleanup(self.client.close)

    def test_lists_match_snapshot(self):
        self.assertEqual(self.client.get("/workers").json(), [
            {"name": "worker-a", "status": "online", "queues": ["default", "emails"]},
            {"name": "worker-b", "status": "offline", "queues": ["default"]},
        ])
        self.assertEqual(self.client.get("/queues").json(), [
            {"name": "default", "depth": 3}, {"name": "emails", "depth": 0},
        ])

    def test_mutations_are_rejected_and_snapshot_unchanged(self):
        before = (self.snapshot.workers(), self.snapshot.queues())
        for path in ("/workers", "/queues"):
            for method in ("post", "put", "patch", "delete"):
                with self.subTest(path=path, method=method):
                    self.assertEqual(getattr(self.client, method)(path).status_code, 405)
        self.assertEqual((self.snapshot.workers(), self.snapshot.queues()), before)

    def test_default_snapshot_is_empty(self):
        with TestClient(create_app()) as client:
            self.assertEqual(client.get("/workers").json(), [])
            self.assertEqual(client.get("/queues").json(), [])

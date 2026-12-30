import unittest

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from queuewatch.app import create_app
from queuewatch.monitor import LocalSnapshot, Queue, Worker


class DiagnosticsTest(unittest.TestCase):
    def test_snapshot_and_read_only(self):
        snapshot = LocalSnapshot(
            worker_data=(Worker("offline", "offline", ("waiting",)),
                         Worker("one", "offline", ("served",)),
                         Worker("two", "online", ("served",)),
                         Worker("unknown", "unknown", ("uncertain",))),
            queue_data=(Queue("empty", 0), Queue("waiting", 2),
                        Queue("served", 1), Queue("uncertain", 1)))
        with TestClient(create_app(snapshot)) as client:
            response = client.get("/queue-worker-diagnostics")
            self.assertEqual(response.status_code, 200)
            self.assertEqual([item["state"] for item in response.json()],
                             ["empty", "unserved", "served", "unknown"])
            self.assertEqual(client.post("/queue-worker-diagnostics").status_code, 405)
        self.assertEqual(snapshot.queue_data[1].depth, 2)
        self.assertEqual(snapshot.worker_data[0].status, "offline")

    def test_unsupported_workers_are_unknown(self):
        class Source:
            def queues(self):
                return (Queue("waiting", 1), Queue("empty", 0))

            def workers(self):
                raise NotImplementedError

        with TestClient(create_app(Source())) as client:
            self.assertEqual([item["state"] for item in client.get(
                "/queue-worker-diagnostics").json()], ["unknown", "empty"])

    def test_empty_worker_snapshot_is_confirmed_unserved(self):
        with TestClient(create_app(LocalSnapshot(queue_data=(Queue("q", 1),)))) as client:
            self.assertEqual(client.get("/queue-worker-diagnostics").json()[0]["state"], "unserved")

    def test_worker_failure_and_recovery_preserve_queue_diagnostics(self):
        class Source:
            failed = True
            def queues(self): return (Queue("waiting", 2), Queue("empty", 0))
            def workers(self):
                if self.failed:
                    raise RedisConnectionError("private connection details")
                return (Worker("worker", "online", ("waiting",)),)

        source = Source()
        with TestClient(create_app(source)) as client:
            for path in ("/workers", "/heartbeats"):
                response = client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Worker source unavailable"})
            self.assertEqual([(item["depth"], item["state"]) for item in
                              client.get("/queue-worker-diagnostics").json()],
                             [(2, "unknown"), (0, "empty")])
            source.failed = False
            self.assertEqual(client.get("/workers").status_code, 200)
            self.assertEqual(client.get("/heartbeats").status_code, 200)
            self.assertEqual(client.get("/queue-worker-diagnostics").json()[0]["state"], "served")

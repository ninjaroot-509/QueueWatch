import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from pydantic import ValidationError

from queuewatch.app import create_app
from queuewatch.monitor import LocalSnapshot, Worker
from queuewatch.snapshot_file import load_snapshot


class HeartbeatTest(unittest.TestCase):
    def test_heartbeat_uses_elapsed_time_across_fall_back(self):
        zone = ZoneInfo('America/New_York')
        heartbeat = datetime(2026, 11, 1, 1, 50, tzinfo=zone, fold=0)
        now = datetime(2026, 11, 1, 1, 10, tzinfo=zone, fold=1)
        source = LocalSnapshot(worker_data=(Worker('w', 'online', (), heartbeat),))
        with TestClient(create_app(source, clock=lambda: now)) as client:
            item = client.get('/heartbeats', params={'stale_after_seconds': 600}).json()[0]
            self.assertEqual((item['state'], item['availability']), ('stale', 'offline'))

    def test_offline_and_reconnection_with_controlled_clock(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        class ChangingSource:
            snapshot = LocalSnapshot(worker_data=(Worker('worker', 'online', (), now - timedelta(seconds=61)),
                                                 Worker('missing', 'online', ())))
            def workers(self):
                return self.snapshot.workers()
            def queues(self):
                return self.snapshot.queues()

        source = ChangingSource()
        with TestClient(create_app(source, clock=lambda: now)) as client:
            before = client.get('/heartbeats').json()
            self.assertEqual([(item['state'], item['availability']) for item in before],
                             [('stale', 'offline'), ('unknown', 'unknown')])
            source.snapshot = LocalSnapshot(worker_data=(Worker('worker', 'online', (), now),
                                                        Worker('missing', 'offline', ())))
            after = client.get('/heartbeats').json()
            self.assertEqual([(item['state'], item['availability']) for item in after],
                             [('fresh', 'online'), ('unknown', 'offline')])

    def test_freshness_and_existing_worker_response(self):
        now = datetime.now(timezone.utc)
        workers = (Worker("fresh", "online", (), now - timedelta(seconds=5)),
                   Worker("stale", "online", (), now - timedelta(seconds=90)),
                   Worker("future", "online", (), now + timedelta(minutes=5)),
                   Worker("missing", "offline", ()))
        snapshot = LocalSnapshot(worker_data=workers)
        with TestClient(create_app(snapshot)) as client:
            result = client.get('/heartbeats', params={'stale_after_seconds': 30})
            self.assertEqual([item['state'] for item in result.json()],
                             ['fresh', 'stale', 'future', 'unknown'])
            self.assertEqual(client.get('/heartbeats', params={'stale_after_seconds': 0}).status_code, 422)
            self.assertEqual(client.post('/heartbeats').status_code, 405)
            self.assertNotIn('last_heartbeat', client.get('/workers').json()[0])
        self.assertEqual(snapshot.workers(), workers)

    def test_json_requires_timezone_and_loads_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'snapshot.json'
            payload = {'workers': [{'name': 'w', 'status': 'online', 'queues': [],
                                    'last_heartbeat': '2026-01-01T00:00:00Z'}], 'queues': []}
            path.write_text(json.dumps(payload))
            self.assertIsNotNone(load_snapshot(path).workers()[0].last_heartbeat.utcoffset())
            payload['workers'][0]['last_heartbeat'] = '2026-01-01T00:00:00'
            path.write_text(json.dumps(payload))
            with self.assertRaises(ValidationError):
                load_snapshot(path)
        with self.assertRaises(ValueError):
            Worker('w', 'online', (), datetime(2026, 1, 1))

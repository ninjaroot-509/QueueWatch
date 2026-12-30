import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from queuewatch.app import create_app
from queuewatch.snapshot_file import load_snapshot


class ScheduledTest(unittest.TestCase):
    def test_snapshot_offsets_missing_and_read_only(self):
        tasks = [{'task_id': 'a', 'name': 'send', 'queue': 'mail', 'eta': '2026-01-01T12:00:00-05:00'},
                 {'task_id': 'b', 'name': 'bill', 'queue': 'billing', 'eta': '2026-01-01T17:00:00Z'}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'snapshot.json'
            path.write_text(json.dumps({'workers': [], 'queues': [], 'scheduled': tasks}))
            before = path.read_bytes()
            with TestClient(create_app(load_snapshot(path))) as api:
                data = api.get('/scheduled').json()
                self.assertEqual([x['queue'] for x in data], ['mail', 'billing'])
                self.assertEqual(datetime.fromisoformat(data[0]['eta']), datetime.fromisoformat(data[1]['eta']))
                self.assertEqual(api.post('/scheduled').status_code, 405)
            self.assertEqual(path.read_bytes(), before)
            path.write_text('{"workers":[],"queues":[]}')
            with TestClient(create_app(load_snapshot(path))) as api:
                self.assertEqual(api.get('/scheduled').json(), [])
            tasks[0]['eta'] = '2026-01-01T12:00:00'
            path.write_text(json.dumps({'workers': [], 'queues': [], 'scheduled': tasks}))
            with self.assertRaises(ValidationError):
                load_snapshot(path)

    def test_unsupported_source(self):
        class Source:
            def workers(self): return ()
            def queues(self): return ()
        with TestClient(create_app(Source())) as api:
            self.assertEqual(api.get('/scheduled').status_code, 501)

    def test_source_can_explicitly_report_unsupported_scheduled_tasks(self):
        class Source:
            def scheduled(self): raise NotImplementedError

        with TestClient(create_app(Source())) as api:
            response = api.get('/scheduled')
            self.assertEqual(response.status_code, 501)
            self.assertEqual(response.json()['detail'], 'Monitoring source does not provide scheduled tasks')

import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi.testclient import TestClient
from pydantic import ValidationError
from queuewatch.app import create_app
from queuewatch.snapshot_file import load_snapshot
from queuewatch.monitor import LocalSnapshot, WaitObservation


class WaitTimesTest(unittest.TestCase):
    def test_waits_use_instants_across_daylight_saving_transitions(self):
        zone = ZoneInfo('America/New_York')
        before = datetime(2026, 11, 1, 1, 50, tzinfo=zone, fold=0)
        after = datetime(2026, 11, 1, 1, 10, tzinfo=zone, fold=1)
        spring_before = datetime(2026, 3, 8, 1, 50, tzinfo=zone)
        spring_after = datetime(2026, 3, 8, 3, 10, tzinfo=zone)
        waits = (WaitObservation('a', 'q', before, after),
                 WaitObservation('b', 'q', spring_before, spring_after))
        with self.assertRaises(ValueError):
            WaitObservation('reversed', 'q', after, before)
        with TestClient(create_app(LocalSnapshot(wait_data=waits))) as client:
            result = client.get('/wait-times').json()
            self.assertEqual([item['wait_seconds'] for item in result['observations']], [1200, 1200])
            self.assertEqual(result['summary'][0]['max_wait_seconds'], 1200)

    def snapshot(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'snapshot.json'
            encoded = json.dumps(data)
            path.write_text(encoded)
            snapshot = load_snapshot(path)
            self.assertEqual(path.read_text(), encoded)
            return snapshot

    def test_missing_zero_and_offsets(self):
        with TestClient(create_app(self.snapshot({'workers': [], 'queues': []}))) as client:
            self.assertEqual(client.get('/wait-times').json(), {'available': False, 'observations': [], 'summary': []})
        waits = [
            {'task_id':'a', 'queue':'q', 'enqueued_at':'2026-01-01T12:00:00+01:00', 'started_at':'2026-01-01T11:00:00Z'},
            {'task_id':'b', 'queue':'q', 'enqueued_at':'2026-01-01T11:00:00Z', 'started_at':'2026-01-01T11:00:10Z'},
            {'task_id':'c', 'queue':'other', 'enqueued_at':'2026-01-01T11:00:00Z', 'started_at':'2026-01-01T11:00:02.5Z'},
        ]
        with TestClient(create_app(self.snapshot({'workers': [], 'queues': [], 'waits': waits}))) as client:
            result = client.get('/wait-times').json()
            self.assertTrue(result['available'])
            self.assertEqual([x['wait_seconds'] for x in result['observations']], [0, 10, 2.5])
            self.assertEqual(result['summary'], [{'queue':'q', 'count':2, 'mean_wait_seconds':5, 'max_wait_seconds':10}, {'queue':'other', 'count':1, 'mean_wait_seconds':2.5, 'max_wait_seconds':2.5}])
            self.assertEqual(client.post('/wait-times').status_code, 405)
        with TestClient(create_app(self.snapshot({'workers': [], 'queues': [], 'waits': []}))) as client:
            self.assertTrue(client.get('/wait-times').json()['available'])
            self.assertEqual(client.get('/wait-times').json()['summary'], [])

    def test_invalid_chronology_and_timezone(self):
        for start in ['2026-01-01T10:59:59Z', '2026-01-01T11:01:00']:
            with self.assertRaises(ValidationError):
                self.snapshot({'workers': [], 'queues': [], 'waits': [{'task_id':'a', 'queue':'q', 'enqueued_at':'2026-01-01T11:00:00Z', 'started_at':start}]})

    def test_unsupported_source(self):
        class Source:
            def queues(self): return ()
            def workers(self): return ()
        with TestClient(create_app(Source())) as client:
            self.assertEqual(client.get('/wait-times').status_code, 501)

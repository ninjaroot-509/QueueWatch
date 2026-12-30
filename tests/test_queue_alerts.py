import unittest
import os
import subprocess
import sys

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from queuewatch.app import create_app
from queuewatch.monitor import Queue


class QueueAlertTest(unittest.TestCase):
    def test_unsupported_queues_are_not_reported_as_empty(self):
        class WorkerOnlySource:
            def queues(self): raise NotImplementedError
            def workers(self): return ()

        with TestClient(create_app(WorkerOnlySource(), queue_thresholds={'mail': 3})) as api:
            self.assertEqual(api.get('/workers').json(), [])
            self.assertEqual(api.get('/queues').status_code, 501)
            self.assertEqual(api.get('/queue-alerts').json(),
                             [{'queue': 'mail', 'threshold': 3, 'depth': None, 'state': 'unknown'}])
            self.assertEqual(api.get('/queue-worker-diagnostics').status_code, 503)

    def test_crossing_recovery_missing_and_broker_failure(self):
        class Source:
            depth = 2
            fail = False

            def queues(self):
                if self.fail:
                    raise RedisConnectionError('synthetic error')
                return (Queue('mail', self.depth), Queue('unconfigured', 100))

        source = Source()
        with TestClient(create_app(source, queue_thresholds={'mail': 3, 'missing': 5})) as api:
            response = api.get('/queue-alerts').json()
            self.assertEqual(response, [{'queue': 'mail', 'threshold': 3, 'depth': 2, 'state': 'normal'},
                                        {'queue': 'missing', 'threshold': 5, 'depth': None, 'state': 'unknown'}])
            source.depth = 3
            self.assertEqual(api.get('/queue-alerts').json()[0]['state'], 'alert')
            source.depth = 1
            self.assertEqual(api.get('/queue-alerts').json()[0]['state'], 'normal')
            source.fail = True
            self.assertEqual([item['state'] for item in api.get('/queue-alerts').json()], ['unknown', 'unknown'])
            self.assertIsNone(api.get('/queue-alerts').json()[0]['depth'])
            self.assertEqual(api.get('/queues').status_code, 503)
            self.assertEqual(api.post('/queue-alerts').status_code, 405)

    def test_optional_and_validated_configuration(self):
        with TestClient(create_app()) as api:
            self.assertEqual(api.get('/queue-alerts').json(), [])
        for values in ({'': 1}, {'mail': -1}, {'mail': True}, {'mail': 1.5}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                create_app(queue_thresholds=values)

    def test_environment_configuration(self):
        env = os.environ.copy()
        for key in ('QUEUEWATCH_SNAPSHOT', 'QUEUEWATCH_REDIS_URL', 'QUEUEWATCH_REDIS_KEYS'):
            env.pop(key, None)
        env['QUEUEWATCH_QUEUE_THRESHOLDS'] = '{"mail": 4}'
        result = subprocess.run([sys.executable, '-c',
            "from fastapi.testclient import TestClient; from queuewatch.app import app; "
            "assert TestClient(app).get('/queue-alerts').json()[0]['state'] == 'unknown'"],
            env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        env['QUEUEWATCH_QUEUE_THRESHOLDS'] = '[]'
        result = subprocess.run([sys.executable, '-c', 'import queuewatch.app'], env=env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)

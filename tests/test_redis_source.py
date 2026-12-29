import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from queuewatch.app import create_app
from queuewatch.redis_source import RedisQueueSource


class RedisSourceTest(unittest.TestCase):
    def test_partial_failure_never_reports_missing_data_as_empty_or_writes(self):
        class ReadOnlySpy:
            def __init__(self):
                self.calls = []
                self.fail = True
                self.data = {'empty': (), 'mail': ('synthetic',)}

            def llen(self, key):
                self.calls.append(('LLEN', key))
                if key == 'mail' and self.fail:
                    raise RedisConnectionError('synthetic interruption')
                return len(self.data[key])

            def __getattr__(self, name):
                raise AssertionError(f'unexpected broker operation: {name}')

        spy = ReadOnlySpy()
        before = dict(spy.data)
        with patch('queuewatch.redis_source.Redis.from_url', return_value=spy):
            source = RedisQueueSource('redis://localhost', ['empty', 'mail'])
            with TestClient(create_app(source)) as api:
                failed = api.get('/queues')
                self.assertEqual(failed.status_code, 503)
                self.assertNotIsInstance(failed.json(), list)
                self.assertEqual(spy.calls, [('LLEN', 'empty'), ('LLEN', 'mail')])
                spy.fail = False
                recovered = api.get('/queues')
                self.assertEqual(recovered.status_code, 200)
                self.assertEqual(recovered.json(), [{'name': 'empty', 'depth': 0},
                                                    {'name': 'mail', 'depth': 1}])
                self.assertEqual(spy.calls, [('LLEN', 'empty'), ('LLEN', 'mail')] * 2)
        self.assertEqual(spy.data, before)

    def test_only_reads_configured_keys_and_failure_is_sanitized(self):
        with patch('queuewatch.redis_source.Redis.from_url') as factory:
            client = factory.return_value
            client.llen.side_effect = [3, 0]
            source = RedisQueueSource('redis://localhost:6379/0', ['mail', 'slow'])
            self.assertEqual([(q.name, q.depth) for q in source.queues()], [('mail', 3), ('slow', 0)])
            self.assertEqual(client.mock_calls, [unittest.mock.call.llen('mail'), unittest.mock.call.llen('slow')])
            self.assertIsNone(factory.call_args.kwargs['driver_info'])
            client.llen.side_effect = RedisConnectionError('secret URL should not escape')
            with TestClient(create_app(source)) as api:
                self.assertEqual(api.get('/workers').status_code, 501)
                self.assertEqual(api.get('/heartbeats').status_code, 501)
                response = api.get('/queues')
                self.assertEqual(response.status_code, 503)
                self.assertNotIn('secret', response.text)
                self.assertEqual(api.post('/queues').status_code, 405)

    def test_configuration_validation(self):
        for url, keys in [('http://localhost', ['q']), ('redis://localhost', []),
                          ('redis://localhost', ['']), ('redis://localhost', ['q', 'q']),
                          ('redis://localhost', [3])]:
            with self.subTest(url=url, keys=keys), self.assertRaises(ValueError):
                RedisQueueSource(url, keys)

    def test_environment_rejects_conflicting_or_incomplete_configuration(self):
        base = os.environ.copy()
        for key in ('QUEUEWATCH_SNAPSHOT', 'QUEUEWATCH_REDIS_URL', 'QUEUEWATCH_REDIS_KEYS'):
            base.pop(key, None)
        cases = [{'QUEUEWATCH_REDIS_URL': 'redis://localhost'},
                 {'QUEUEWATCH_REDIS_URL': 'redis://localhost', 'QUEUEWATCH_REDIS_KEYS': '{}'},
                 {'QUEUEWATCH_REDIS_URL': 'redis://localhost', 'QUEUEWATCH_REDIS_KEYS': '["q"]', 'QUEUEWATCH_SNAPSHOT': 'x'}]
        for overrides in cases:
            with self.subTest(overrides=overrides):
                result = subprocess.run([sys.executable, '-c', 'import queuewatch.app'], env={**base, **overrides}, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)

    @unittest.skipUnless(shutil.which('redis-server'), 'redis-server is not installed')
    def test_isolated_redis_reads_preserve_list_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            socket_path = os.path.join(directory, 'redis.sock')
            server = subprocess.Popen(['redis-server', '--port', '0', '--unixsocket', socket_path,
                                       '--save', '', '--appendonly', 'no', '--dir', directory],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: server.poll() is None and server.terminate())
            client = Redis(unix_socket_path=socket_path, socket_connect_timeout=0.2)
            try:
                for _ in range(50):
                    try:
                        if client.ping(): break
                    except RedisConnectionError:
                        if server.poll() is not None: self.fail('Redis test server failed to start')
                        time.sleep(0.05)
                else:
                    self.fail('Redis test server did not become ready')
                client.rpush('mail', 'synthetic-a', 'synthetic-b')
                before = client.lrange('mail', 0, -1)
                source = RedisQueueSource(f'unix://{socket_path}', ['mail', 'empty'])
                with TestClient(create_app(source)) as api:
                    self.assertEqual(api.get('/queues').json(), [{'name': 'mail', 'depth': 2}, {'name': 'empty', 'depth': 0}])
                    self.assertEqual(api.get('/events').status_code, 501)
                self.assertEqual(client.lrange('mail', 0, -1), before)
                self.assertFalse(client.exists('empty'))
                client.execute_command('ACL', 'SETUSER', 'reader', 'reset', 'on',
                                       '>synthetic-password', '~mail', '~empty', '+llen')
                restricted = RedisQueueSource(f'unix://reader:synthetic-password@{socket_path}', ['mail', 'empty'])
                with TestClient(create_app(restricted)) as api:
                    self.assertEqual(api.get('/queues').json(), [{'name': 'mail', 'depth': 2}, {'name': 'empty', 'depth': 0}])
                restricted.client.close()
                client.set('not-a-list', 'synthetic')
                wrong_type = RedisQueueSource(f'unix://{socket_path}', ['not-a-list'])
                with TestClient(create_app(wrong_type)) as api:
                    self.assertEqual(api.get('/queues').status_code, 503)
                self.assertEqual(client.get('not-a-list'), b'synthetic')
                wrong_type.client.close()
                source.client.close()
            finally:
                client.close()
                server.terminate()
                server.wait(timeout=5)

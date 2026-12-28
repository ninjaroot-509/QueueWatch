"""Read only the lengths of explicitly configured Redis list keys."""

from urllib.parse import urlsplit

from redis import Redis

from queuewatch.monitor import Queue


class RedisQueueSource:
    def __init__(self, url: str, keys: list[str]):
        if urlsplit(url).scheme not in ("redis", "rediss", "unix"):
            raise ValueError("Redis URL must use redis://, rediss:// or unix://")
        if not keys or any(not isinstance(key, str) or not key for key in keys):
            raise ValueError("Redis queue keys must be a non-empty list of non-empty strings")
        if len(set(keys)) != len(keys):
            raise ValueError("Redis queue keys must be unique")
        self.keys = tuple(keys)
        self.client = Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2,
                                     driver_info=None)

    def workers(self):
        raise NotImplementedError("Redis queue source does not provide worker status")

    def queues(self):
        return tuple(Queue(key, self.client.llen(key)) for key in self.keys)

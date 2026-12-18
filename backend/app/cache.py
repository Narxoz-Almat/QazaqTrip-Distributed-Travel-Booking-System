import json
from decimal import Decimal
import redis

from app.config import settings


_client = None


def get_redis():
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=1)
    return _client


def cache_get(key: str):
    try:
        value = get_redis().get(key)
        return json.loads(value) if value else None
    except redis.RedisError:
        return None


def cache_set(key: str, value, ttl: int = 60) -> None:
    try:
        get_redis().setex(key, ttl, json.dumps(value, default=str))
    except redis.RedisError:
        pass


def cache_delete(pattern: str) -> None:
    try:
        client = get_redis()
        for key in client.scan_iter(pattern):
            client.delete(key)
    except redis.RedisError:
        pass

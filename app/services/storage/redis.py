"""Wrapper mínimo sobre redis-py.

El cliente de redis-py es thread-safe (usa su propio pool de conexiones).
Se crea de forma perezosa por el ServiceProvider, así que cada worker de
gunicorn tiene su propio pool tras el fork.
"""
from __future__ import annotations

from typing import Any

import redis


class RedisClient:
    def __init__(self, url: str, socket_timeout: float = 5.0, **client_kwargs: Any) -> None:
        if not url:
            raise ValueError("REDIS_URL no está configurada")
        self._client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_timeout=socket_timeout,
            socket_connect_timeout=socket_timeout,
            health_check_interval=30,
            **client_kwargs,
        )

    @property
    def client(self) -> redis.Redis:
        """Acceso al cliente crudo para operaciones no cubiertas por el wrapper."""
        return self._client

    def get(self, key: str) -> str | None:
        return self._client.get(key)

    def set(self, key: str, value: str, ttl_seconds: int | None = None) -> None:
        self._client.set(key, value, ex=ttl_seconds)

    def delete(self, *keys: str) -> int:
        return self._client.delete(*keys)

    def increment(self, key: str, ttl_seconds: int | None = None) -> int:
        """INCR atómico. El TTL se fija solo al crear la clave (ventana fija)."""
        with self._client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            if ttl_seconds:
                pipe.expire(key, ttl_seconds, nx=True)
            return pipe.execute()[0]

    def ping(self) -> bool:
        return bool(self._client.ping())

    def close(self) -> None:
        self._client.close()

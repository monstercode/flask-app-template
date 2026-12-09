"""Wrapper mínimo sobre redis-py.

El cliente de redis-py es thread-safe (usa su propio pool de conexiones).
Se crea de forma perezosa por el ServiceProvider, así que cada worker de
gunicorn tiene su propio pool tras el fork.

Autenticación (opcional):
  - Solo contraseña (requirepass): password="..." (usuario `default`).
  - ACL de Redis 6+ (usuario + contraseña): username="..." y password="...".
  Pasarlos por separado evita tener que escapar caracteres especiales en la URL.
  Si se pasan, tienen prioridad sobre los que traiga la URL.

Prefijo (opcional): `key_prefix` se antepone a las claves en get, set, delete e
increment, separado por ":", p.ej. key_prefix="app" -> la clave "foo" se guarda
como "app:foo". Sin prefijo, la clave queda tal cual.
Sirve para compartir un Redis entre apps o para limitar un usuario ACL a ~app:*.
El cliente crudo (`client`) NO aplica el prefijo.
"""
from __future__ import annotations

from typing import Any

import redis


class RedisClient:
    def __init__(
        self,
        url: str,
        username: str | None = None,
        password: str | None = None,
        key_prefix: str | None = None,
        socket_timeout: float = 5.0,
        **client_kwargs: Any,
    ) -> None:
        if not url:
            raise ValueError("REDIS_URL no está configurada")

        # Las variables de entorno no definidas llegan como None: no pisan la URL.
        auth = {key: value for key, value in (("username", username), ("password", password)) if value}
        self._client = redis.Redis.from_url(
            url,
            decode_responses=True,
            socket_timeout=socket_timeout,
            socket_connect_timeout=socket_timeout,
            health_check_interval=30,
            **auth,
            **client_kwargs,
        )
        self.key_prefix = key_prefix or ""

    @property
    def client(self) -> redis.Redis:
        """Acceso al cliente crudo para operaciones no cubiertas por el wrapper (sin prefijo)."""
        return self._client

    def key(self, key: str) -> str:
        """Clave real en Redis: "<prefijo>:<clave>", o la clave tal cual si no hay prefijo."""
        return f"{self.key_prefix}:{key}" if self.key_prefix else key

    def get(self, key: str) -> str | None:
        return self._client.get(self.key(key))

    def set(self, key: str, value: str, ttl_seconds: int | None = None) -> None:
        self._client.set(self.key(key), value, ex=ttl_seconds)

    def delete(self, *keys: str) -> int:
        return self._client.delete(*(self.key(key) for key in keys))

    def increment(self, key: str, ttl_seconds: int | None = None) -> int:
        """INCR atómico. El TTL se fija solo al crear la clave (ventana fija)."""
        full_key = self.key(key)
        with self._client.pipeline(transaction=True) as pipe:
            pipe.incr(full_key)
            if ttl_seconds:
                pipe.expire(full_key, ttl_seconds, nx=True)
            return pipe.execute()[0]

    def ping(self) -> bool:
        return bool(self._client.ping())

    def close(self) -> None:
        self._client.close()

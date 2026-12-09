import time

import pytest
import redis

from core.storage.db_redis import RedisClient


# ------------------------------------------------------------------ conexión


def test_service_provider_builds_redis_singleton(cache):
    from core.container import services

    assert isinstance(cache, RedisClient)
    assert services.get("storage.redis") is cache


def test_connects_with_password(cache):
    assert cache.ping() is True


def test_password_from_url_also_works(redis_env, redis_container):
    host_port = redis_env["REDIS_URL"].removeprefix("redis://")
    client = RedisClient(f"redis://:{redis_container.password}@{host_port}")
    try:
        assert client.ping() is True
    finally:
        client.close()


def test_rejects_missing_password(redis_env):
    client = RedisClient(redis_env["REDIS_URL"])
    try:
        with pytest.raises(redis.AuthenticationError):
            client.ping()
    finally:
        client.close()


def test_rejects_wrong_password(redis_env):
    client = RedisClient(redis_env["REDIS_URL"], password="incorrecta")
    try:
        with pytest.raises(redis.AuthenticationError):
            client.ping()
    finally:
        client.close()


def test_requires_url():
    with pytest.raises(ValueError):
        RedisClient(None)


# ---------------------------------------------------------------- operaciones


def test_set_get_delete(cache):
    cache.set("greeting", "hola")

    assert cache.get("greeting") == "hola"
    assert cache.delete("greeting") == 1
    assert cache.get("greeting") is None


def test_set_with_ttl_expires(cache, redis_admin):
    cache.set("temp", "1", ttl_seconds=1)

    assert 0 < redis_admin.ttl("temp") <= 1
    time.sleep(1.2)
    assert cache.get("temp") is None


def test_increment_sets_ttl_only_on_creation(cache, redis_admin):
    assert cache.increment("counter", ttl_seconds=60) == 1
    redis_admin.expire("counter", 30)

    assert cache.increment("counter", ttl_seconds=60) == 2
    # La ventana es fija: el segundo INCR no renueva el TTL.
    assert redis_admin.ttl("counter") <= 30


# --------------------------------------------------------------------- prefijo


@pytest.fixture
def prefixed(redis_env, cache):
    client = RedisClient(redis_env["REDIS_URL"], password=redis_env["REDIS_PASSWORD"], key_prefix="app")
    yield client
    client.close()


@pytest.mark.parametrize("key_prefix, expected", [("app", "app:user:1"), ("", "user:1"), (None, "user:1")])
def test_key_separates_prefix_with_colon_only_when_there_is_a_prefix(key_prefix, expected):
    assert RedisClient("redis://localhost:6379/0", key_prefix=key_prefix).key("user:1") == expected


def test_key_prefix_is_applied_to_set_and_get(prefixed, redis_admin):
    prefixed.set("user:1", "javier")

    assert redis_admin.get("app:user:1") == "javier"
    assert redis_admin.get("user:1") is None
    assert prefixed.get("user:1") == "javier"


def test_key_prefix_is_applied_to_delete(prefixed, redis_admin):
    redis_admin.set("app:a", "1")
    redis_admin.set("app:b", "2")
    redis_admin.set("a", "sin prefijo")

    assert prefixed.delete("a", "b") == 2
    assert redis_admin.get("a") == "sin prefijo"


def test_key_prefix_is_applied_to_increment(prefixed, redis_admin):
    prefixed.increment("hits", ttl_seconds=60)
    prefixed.increment("hits", ttl_seconds=60)

    assert redis_admin.get("app:hits") == "2"
    assert redis_admin.ttl("app:hits") > 0


def test_raw_client_does_not_apply_key_prefix(prefixed, redis_admin):
    prefixed.client.set("raw", "1")

    assert redis_admin.get("raw") == "1"


# ------------------------------------------------------------- ACL (usuario)


@pytest.fixture
def acl_user(redis_admin, cache):
    """Usuario ACL que solo puede tocar claves app:*."""
    username, password = "app_user", "app-user-password"
    redis_admin.acl_setuser(
        username, enabled=True, passwords=[f"+{password}"], keys=["app:*"], commands=["+@all"], reset=True
    )
    yield username, password
    redis_admin.acl_deluser(username)


def test_acl_user_with_matching_key_prefix_can_operate(redis_env, acl_user, redis_admin):
    username, password = acl_user
    client = RedisClient(redis_env["REDIS_URL"], username=username, password=password, key_prefix="app")
    try:
        client.set("session", "ok")
        assert client.get("session") == "ok"
        assert client.increment("counter") == 1
        assert redis_admin.get("app:session") == "ok"
    finally:
        client.close()


def test_acl_user_cannot_touch_keys_outside_its_pattern(redis_env, acl_user):
    username, password = acl_user
    client = RedisClient(redis_env["REDIS_URL"], username=username, password=password)
    try:
        with pytest.raises(redis.exceptions.NoPermissionError):
            client.set("session", "sin prefijo")
    finally:
        client.close()

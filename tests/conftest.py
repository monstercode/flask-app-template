"""Fixtures compartidas.

Los tests de integración levantan PostgreSQL y Redis reales en Docker con
testcontainers (un contenedor de cada uno por sesión de pytest). Requiere Docker.
"""
import secrets
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

# Mismas imágenes que docker-compose.yml.
POSTGRES_IMAGE = "postgres:17-alpine"
REDIS_IMAGE = "redis:7-alpine"


@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer(POSTGRES_IMAGE, driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def postgres_env(postgres_container):
    """Expone el contenedor con las mismas variables POSTGRES_* que usa storage.yaml."""
    env = {
        "POSTGRES_HOST": postgres_container.get_container_host_ip(),
        "POSTGRES_PORT": str(postgres_container.get_exposed_port(5432)),
        "POSTGRES_USER": postgres_container.username,
        "POSTGRES_PASSWORD": postgres_container.password,
        "POSTGRES_DB": postgres_container.dbname,
    }
    monkeypatch = pytest.MonkeyPatch()
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    yield env
    monkeypatch.undo()


def postgres_conninfo(env, dbname=None):
    return make_conninfo(
        host=env["POSTGRES_HOST"],
        port=env["POSTGRES_PORT"],
        user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"],
        dbname=dbname or env["POSTGRES_DB"],
    )


@pytest.fixture
def empty_database(postgres_env, monkeypatch):
    """Base de datos nueva y vacía en el contenedor; POSTGRES_DB apunta a ella durante el test."""
    name = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(postgres_conninfo(postgres_env), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    monkeypatch.setenv("POSTGRES_DB", name)

    yield postgres_conninfo(postgres_env, dbname=name)

    with psycopg.connect(postgres_conninfo(postgres_env), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def db(postgres_env):
    """storage.postgresql resuelto por el ServiceProvider, como en la app."""
    from core.container import services

    database = services.get("storage.postgresql")
    yield database
    database.close()


# ---------------------------------------------------------------------- Redis


@pytest.fixture(scope="session")
def redis_container():
    # Con contraseña (requirepass), como en docker-compose.yml.
    with RedisContainer(REDIS_IMAGE, password=secrets.token_urlsafe(24)) as container:
        yield container


@pytest.fixture(scope="session")
def redis_env(redis_container):
    """Expone el contenedor con las mismas variables REDIS_* que usa storage.yaml."""
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(redis_container.port)
    env = {"REDIS_URL": f"redis://{host}:{port}/0", "REDIS_PASSWORD": redis_container.password}
    monkeypatch = pytest.MonkeyPatch()
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    yield env
    monkeypatch.undo()


@pytest.fixture(scope="session")
def redis_admin(redis_container):
    """Cliente crudo de redis-py con la contraseña del contenedor, para preparar y verificar."""
    client = redis_container.get_client(decode_responses=True)
    yield client
    client.close()


@pytest.fixture(scope="session")
def cache_service(redis_env):
    """storage.redis resuelto por el ServiceProvider, como en la app."""
    from core.container import services

    cache = services.get("storage.redis")
    yield cache
    cache.close()


@pytest.fixture
def cache(cache_service, redis_admin):
    """storage.redis con la base vacía en cada test."""
    redis_admin.flushdb()
    yield cache_service
    redis_admin.flushdb()

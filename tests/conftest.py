"""Fixtures compartidas.

Los tests de integración levantan un PostgreSQL real en Docker con testcontainers
(un contenedor por sesión de pytest). Requiere Docker corriendo.
"""
import pytest
from testcontainers.community.postgres import PostgresContainer

# Misma imagen que docker-compose.yml.
POSTGRES_IMAGE = "postgres:17-alpine"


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


@pytest.fixture(scope="session")
def db(postgres_env):
    """storage.postgresql resuelto por el ServiceProvider, como en la app."""
    from app_services import services

    database = services.get("storage.postgresql")
    yield database
    database.close()

"""Cada servicio definido en los YAML se puede instanciar.

Atrapa en CI lo que el ServiceProvider solo detecta en el primer services.get()
(en producción, el primer request): errores de tipeo en `class:`, imports rotos,
argumentos que no coinciden con el __init__...

Lo que abriría una conexión real al construirse se reemplaza por un mock.
"""
from contextlib import ExitStack
from unittest import mock

import pytest

from core.container import DEFINITION_FILES, services
from core.libs.service_provider import ServiceProvider

# Lo que conecta (o podría conectar) al instanciarse. Si agregás un servicio
# cuyo __init__ abre una conexión, agregá aquí su patch.
NETWORK_PATCHES = (
    # Postgresql abre el pool en __init__ (open=True), que conecta en segundo plano.
    "core.storage.db_postgresql.ConnectionPool",
    # redis-py no conecta hasta el primer comando; se mockea igual para no depender de eso.
    "core.storage.db_redis.redis.Redis.from_url",
)

# Valores falsos para las variables de entorno de los YAML. Las no listadas reciben "test".
FAKE_ENV = {
    "POSTGRES_PORT": "5432",
    "REDIS_URL": "redis://localhost:6379/0",
}


@pytest.fixture
def fake_env(monkeypatch):
    for config in services.all_services_config.values():
        values = [*config["arguments"], *config["named_arguments"].values()]
        for value in values:
            if isinstance(value, str) and value.startswith("$"):
                name = value[1:]
                monkeypatch.setenv(name, FAKE_ENV.get(name, "test"))


@pytest.fixture
def provider(fake_env):
    """ServiceProvider nuevo (sin singletons compartidos con otros tests) y sin red."""
    with ExitStack() as stack:
        for target in NETWORK_PATCHES:
            stack.enter_context(mock.patch(target))
        yield ServiceProvider(*DEFINITION_FILES)


def test_there_are_services_defined():
    assert services.get_all_services_names()


@pytest.mark.parametrize("service_name", services.get_all_services_names())
def test_service_can_be_instantiated(provider, service_name):
    instance = provider.get(service_name)

    module_path, _, class_name = provider.all_services_config[service_name]["class"].rpartition(".")
    assert type(instance).__module__ == module_path
    assert type(instance).__name__ == class_name

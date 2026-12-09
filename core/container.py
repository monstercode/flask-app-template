"""ServiceProvider compartido por web, jobs y commands:

    from core.container import services

Crea el ServiceProvider con las definiciones YAML de core/definitions.

Los servicios se instancian de forma perezosa en el primer services.get(), así que
con gunicorn cada worker abre sus propias conexiones después del fork.
"""
from pathlib import Path

from core.libs.service_provider import ServiceProvider

BASE_DIR = Path(__file__).resolve().parent
DEFINITIONS_DIR = BASE_DIR / "definitions"

DEFINITION_FILES = (
    DEFINITIONS_DIR / "storage.yaml",
    DEFINITIONS_DIR / "integrations.yaml",
    DEFINITIONS_DIR / "use_cases.yaml",
)

services = ServiceProvider(*DEFINITION_FILES)


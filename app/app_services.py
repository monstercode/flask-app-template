"""ServiceProvider compartido por la app Flask y los comandos CLI.

Crea el ServiceProvider con las definiciones YAML de services/definitions.

Los servicios se instancian de forma perezosa en el primer services.get(), así que
con gunicorn cada worker abre sus propias conexiones después del fork.
"""
from pathlib import Path

from libs.service_provider import ServiceProvider

BASE_DIR = Path(__file__).resolve().parent
DEFINITIONS_DIR = BASE_DIR / "services" / "definitions"

DEFINITION_FILES = (
    DEFINITIONS_DIR / "storage.yaml",
    DEFINITIONS_DIR / "integrations.yaml",
    DEFINITIONS_DIR / "use_cases.yaml",
)

services = ServiceProvider(*DEFINITION_FILES)


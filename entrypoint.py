"""Entrypoint del contenedor.

1. Aplica las migraciones pendientes (migrations/runner.py).
2. Reemplaza este proceso (os.execv) por el proceso elegido con APP_PROCESS:

   APP_PROCESS=web            (por defecto) gunicorn con la app Flask (web.server)
   APP_PROCESS=jobs.<nombre>  python -m jobs.<nombre>, p.ej. un CronJob de Kubernetes

Los argumentos que reciba este script se pasan al proceso final:

    docker compose run --rm -e APP_PROCESS=jobs.<nombre> app [args]

Los commands/ no pasan por aquí: se corren a mano y no migran
(python -m commands.<nombre>).

Con exec el proceso final hereda el PID (1 en Docker) y recibe las señales
(SIGTERM al parar el contenedor) directamente, sin un proceso intermedio.
"""
import os
import sys
from pathlib import Path

from core.logger import logger
from migrations.runner import run_migrations

# La raíz del repo es la raíz de los imports (core, web, jobs, commands, migrations).
ROOT_DIR = Path(__file__).resolve().parent
JOBS_DIR = ROOT_DIR / "jobs"
GUNICORN_CONFIG = ROOT_DIR / "gunicorn.conf.py"

WEB_PROCESS = "web"
JOBS_PACKAGE = "jobs"


def available_processes():
    jobs = sorted(
        f"{JOBS_PACKAGE}.{path.stem}" for path in JOBS_DIR.glob("*.py") if not path.stem.startswith("_")
    )
    return [WEB_PROCESS, *jobs]


def build_argv(process, extra_args):
    # Solo procesos conocidos (web o un módulo de jobs/): evita ejecutar módulos arbitrarios.
    options = available_processes()
    if process not in options:
        raise SystemExit(f"APP_PROCESS='{process}' no es válido. Opciones: {', '.join(options)}")

    if process == WEB_PROCESS:
        return [
            sys.executable, "-m", "gunicorn",
            "--config", str(GUNICORN_CONFIG),
            "web.server:flask_app",
            *extra_args,
        ]
    return [sys.executable, "-m", process, *extra_args]


def main():
    process = os.getenv("APP_PROCESS", WEB_PROCESS).strip()

    with logger.context(execution="entrypoint"):
        argv = build_argv(process, sys.argv[1:])
        run_migrations()
        logger.info("Starting %s", process)

    sys.stdout.flush()
    sys.stderr.flush()
    # `python -m` y gunicorn agregan el directorio actual al sys.path: desde la
    # raíz, `core`, `web` y `jobs` se importan sin tocar sys.path.
    os.chdir(ROOT_DIR)
    os.execv(argv[0], argv)


if __name__ == "__main__":
    main()

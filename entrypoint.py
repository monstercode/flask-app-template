"""Entrypoint del contenedor.

1. Aplica las migraciones pendientes de yoyo (app/migrations).
2. Reemplaza este proceso (os.execv) por el proceso elegido con APP_PROCESS:

   APP_PROCESS=web            (por defecto) gunicorn con la app Flask
   APP_PROCESS=<comando>      python app/commands/<comando>.py, p.ej. create_user

Los argumentos que reciba este script se pasan al proceso final:

    docker compose run --rm -e APP_PROCESS=create_user app javier

Con exec el proceso final hereda el PID (1 en Docker) y recibe las señales
(SIGTERM al parar el contenedor) directamente, sin un proceso intermedio.

Migrar en cada arranque es seguro: las migraciones aplicadas se saltan y el lock
de yoyo serializa varias réplicas que arranquen a la vez.
"""
import os
import sys
from pathlib import Path
from urllib.parse import quote

from yoyo import get_backend, read_migrations

ROOT_DIR = Path(__file__).resolve().parent
APP_DIR = ROOT_DIR / "app"
MIGRATIONS_DIR = APP_DIR / "migrations"
COMMANDS_DIR = APP_DIR / "commands"
GUNICORN_CONFIG = ROOT_DIR / "gunicorn.conf.py"

# El código de la app importa sus módulos desde app/ (app_logger, libs, services...).
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from app_logger import logger  # noqa: E402

WEB_PROCESS = "web"
MIGRATIONS_LOCK_TIMEOUT_SECONDS = 120


def database_url():
    missing = [name for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB") if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Faltan variables de entorno: {', '.join(missing)}")

    user = quote(os.environ["POSTGRES_USER"], safe="")
    password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    dbname = quote(os.environ["POSTGRES_DB"], safe="")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{dbname}"


def run_migrations(migrations_dir=MIGRATIONS_DIR):
    """Aplica las migraciones pendientes y devuelve sus ids (lista vacía si no había)."""
    backend = get_backend(database_url())
    try:
        migrations = read_migrations(str(migrations_dir))
        with backend.lock(timeout=MIGRATIONS_LOCK_TIMEOUT_SECONDS):
            pending = backend.to_apply(migrations)
            if pending:
                backend.apply_migrations(pending)
    finally:
        # Que la conexión no quede abierta en el proceso que reemplaza a este.
        backend.connection.close()

    applied = [migration.id for migration in pending]
    if applied:
        logger.info("Applied migrations: %s", ", ".join(applied))
    else:
        logger.info("Database is up to date")
    return applied


def available_commands():
    return sorted(
        path.stem for path in COMMANDS_DIR.glob("*.py") if not path.stem.startswith("_")
    )


def build_argv(process, extra_args):
    if process == WEB_PROCESS:
        return [
            sys.executable, "-m", "gunicorn",
            "--config", str(GUNICORN_CONFIG),
            "--chdir", str(APP_DIR),
            "app_flask:flask_app",
            *extra_args,
        ]

    # Solo nombres de commands/ (sin rutas): evita ejecutar archivos arbitrarios.
    commands = available_commands()
    if process not in commands:
        raise SystemExit(
            f"APP_PROCESS='{process}' no es válido. Opciones: {', '.join([WEB_PROCESS, *commands])}"
        )
    return [sys.executable, str(COMMANDS_DIR / f"{process}.py"), *extra_args]


def main():
    process = os.getenv("APP_PROCESS", WEB_PROCESS).strip()

    with logger.context(execution="entrypoint"):
        argv = build_argv(process, sys.argv[1:])
        run_migrations()
        logger.info("Starting %s", process)

    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(argv[0], argv)


if __name__ == "__main__":
    main()

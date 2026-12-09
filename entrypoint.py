"""Entrypoint del contenedor.

1. Aplica las migraciones pendientes de yoyo (app/migrations).
2. Reemplaza este proceso (os.execv) por el proceso elegido con APP_PROCESS:

   APP_PROCESS=web            (por defecto) gunicorn con la app Flask
   APP_PROCESS=<comando>      python app/commands/<comando>.py, p.ej. create_user

Los argumentos que reciba este script se pasan al proceso final:

    docker compose run --rm -e APP_PROCESS=create_user app javier

Con exec el proceso final hereda el PID (1 en Docker) y recibe las señales
(SIGTERM al parar el contenedor) directamente, sin un proceso intermedio.

Migrar en cada arranque es seguro aunque arranquen varias réplicas a la vez:
ver "Lock de migraciones" más abajo.
"""
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlencode

import psycopg
from psycopg.conninfo import make_conninfo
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


# =============================================================================
# Lock de migraciones
# =============================================================================
#
# Problema: en un deploy arrancan varios pods a la vez y todos ejecutan este
# entrypoint. Solo uno debe migrar; los demás esperan a que termine.
#
# yoyo trae su propio lock, pero es una FILA en la tabla `yoyo_lock`: se inserta
# al empezar y se borra al terminar (en un `finally`). Si el pod muere a mitad de
# la migración (SIGKILL de Kubernetes, OOMKilled, se cae el nodo), el `finally`
# no corre y la fila queda para siempre. La fila no tiene TTL: los pods
# siguientes esperan su timeout y fallan, en bucle, hasta que alguien ejecute
# `yoyo break-lock` a mano.
#
# Un TTL tampoco sirve: si es corto, una migración larga (p.ej. un CREATE INDEX
# sobre una tabla grande) sigue corriendo cuando el lock "expira" y otro pod
# empieza la misma migración en paralelo; si es largo, volvemos al problema de
# esperar a un pod muerto.
#
# Solución: un ADVISORY LOCK de PostgreSQL (pg_advisory_lock). Es un lock que no
# está asociado a ninguna tabla, identificado por un número, y pertenece a la
# SESIÓN que lo toma: PostgreSQL lo libera solo cuando esa conexión se cierra,
# por la razón que sea. No hay TTL que adivinar:
#
#   - El proceso termina bien o falla con una excepción -> se cierra la conexión.
#   - El proceso muere de golpe (SIGKILL, OOM) -> el kernel del pod cierra el
#     socket y PostgreSQL ve la desconexión al instante.
#   - El nodo desaparece sin cerrar nada (corte de red) -> PostgreSQL no se
#     entera solo; por eso la sesión activa keepalives TCP del lado del
#     servidor (SESSION_OPTIONS): detecta al cliente muerto en ~25 s.
#
# Flujo de run_migrations():
#
#   1. Toma el advisory lock en una conexión dedicada (esperando, como máximo
#      MIGRATIONS_LOCK_TIMEOUT_SECONDS, si otro pod lo tiene).
#   2. Con el advisory lock tomado, NINGÚN otro proceso puede estar migrando.
#      Por lo tanto, si hay una fila en `yoyo_lock`, es de un proceso que murió:
#      se borra (break_lock) en vez de esperarla.
#   3. Aplica las migraciones con yoyo (que además toma su propio lock de fila,
#      por compatibilidad con quien use la CLI de yoyo).
#   4. Cierra la conexión del lock -> el siguiente pod entra, ve que no hay nada
#      pendiente y sigue de largo.
#
# IMPORTANTE: todo el que migre esta base tiene que pasar por aquí. Si alguien
# ejecuta `yoyo apply` a mano, saltea el advisory lock, y un pod que arranque
# en ese momento borraría su fila de `yoyo_lock` creyéndola huérfana.

# Identificador del advisory lock: cualquier bigint, igual en todos los pods y
# distinto de otros advisory locks que use la aplicación sobre la misma base.
MIGRATIONS_ADVISORY_LOCK_ID = 7_241_003_118

# Cuánto espera un pod a que otro termine de migrar antes de fallar el arranque.
# Si tus migraciones pueden tardar más, súbelo (y el startupProbe de Kubernetes).
MIGRATIONS_LOCK_TIMEOUT_SECONDS = 120
LOCK_POLL_INTERVAL_SECONDS = 1

# Parámetros de sesión de PostgreSQL para las conexiones de migración (se pasan
# como `options`, se aplican del lado del servidor y solo a esta sesión):
#
#   tcp_keepalives_*: el servidor sondea el socket tras 10 s de inactividad, cada
#     5 s, y da al cliente por muerto tras 3 fallos (~25 s). Sin esto, una sesión
#     cuyo pod desapareció sin cerrar la conexión podría retener el advisory lock
#     durante horas (lo que tarde el keepalive por defecto del sistema).
#
#   client_connection_check_interval (PostgreSQL 14+): mientras ejecuta una
#     sentencia, el servidor comprueba cada 5 s si el cliente sigue conectado y,
#     si no, la aborta. Sin esto, si el pod muere durante un CREATE INDEX largo,
#     la sentencia seguiría hasta el final reteniendo los locks de la tabla, y el
#     siguiente pod quedaría esperándolos aunque ya tenga el advisory lock.
SESSION_OPTIONS = " ".join(
    f"-c {name}={value}"
    for name, value in (
        ("tcp_keepalives_idle", 10),
        ("tcp_keepalives_interval", 5),
        ("tcp_keepalives_count", 3),
        ("client_connection_check_interval", "5s"),
    )
)


class MigrationsLockTimeout(RuntimeError):
    pass


def database_params():
    missing = [name for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB") if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Faltan variables de entorno: {', '.join(missing)}")

    return {
        "user": os.environ["POSTGRES_USER"],
        "password": os.environ["POSTGRES_PASSWORD"],
        "host": os.getenv("POSTGRES_HOST", "localhost"),
        "port": os.getenv("POSTGRES_PORT", "5432"),
        "dbname": os.environ["POSTGRES_DB"],
    }


def database_url():
    """URL para yoyo. Los parámetros del query string llegan tal cual a psycopg.connect()."""
    params = database_params()
    user = quote(params["user"], safe="")
    password = quote(params["password"], safe="")
    dbname = quote(params["dbname"], safe="")
    query = urlencode({"options": SESSION_OPTIONS})
    return f"postgresql+psycopg://{user}:{password}@{params['host']}:{params['port']}/{dbname}?{query}"


@contextmanager
def migrations_lock(timeout=None):
    """Advisory lock de migraciones, ligado a una conexión dedicada (ver arriba).

    Devuelve la conexión que lo mantiene; cerrarla libera el lock.
    """
    timeout = MIGRATIONS_LOCK_TIMEOUT_SECONDS if timeout is None else timeout
    # autocommit: el lock es de sesión, no depende de ninguna transacción.
    conn = psycopg.connect(make_conninfo(**database_params(), options=SESSION_OPTIONS), autocommit=True)
    try:
        deadline = time.monotonic() + timeout
        waiting_logged = False
        # pg_try_advisory_lock no bloquea: devuelve false si otro lo tiene. Así
        # podemos acotar la espera y loguear, en vez de quedar colgados.
        while not conn.execute(
            "SELECT pg_try_advisory_lock(%s)", (MIGRATIONS_ADVISORY_LOCK_ID,)
        ).fetchone()[0]:
            if time.monotonic() >= deadline:
                raise MigrationsLockTimeout(
                    f"Otro proceso sigue migrando después de {timeout} s "
                    f"(advisory lock {MIGRATIONS_ADVISORY_LOCK_ID})"
                )
            if not waiting_logged:
                logger.info("Another process is migrating, waiting for the lock")
                waiting_logged = True
            time.sleep(LOCK_POLL_INTERVAL_SECONDS)

        yield conn
    finally:
        # Cerrar la conexión libera el advisory lock; no hace falta pg_advisory_unlock.
        conn.close()


def run_migrations(migrations_dir=MIGRATIONS_DIR):
    """Aplica las migraciones pendientes y devuelve sus ids (lista vacía si no había)."""
    with migrations_lock():
        backend = get_backend(database_url())
        try:
            # Con el advisory lock tomado nadie más está migrando: una fila en
            # yoyo_lock solo puede ser de un proceso que murió sin borrarla.
            stale = backend.execute(f"SELECT pid, ctime FROM {backend.lock_table_quoted}").fetchall()
            if stale:
                logger.warning("Removing stale yoyo lock left by a dead process: %s", stale)
                backend.break_lock()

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

"""Las migraciones se aplican de verdad sobre un PostgreSQL vacío.

Si una migración tiene un error de sintaxis, referencia algo que no existe o
depende de otra mal declarada, estos tests fallan en CI antes del deploy
(donde fallaría el arranque de los pods, porque entrypoint.py migra al arrancar).
"""
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import psycopg
import pytest
from yoyo import get_backend, read_migrations

from migrations import runner

ROOT_DIR = Path(__file__).resolve().parents[1]


def migration_ids(migrations_dir):
    return [migration.id for migration in read_migrations(str(migrations_dir))]


def table_exists(conninfo, table):
    with psycopg.connect(conninfo) as conn:
        return conn.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]


@pytest.fixture
def sample_migrations_dir(tmp_path):
    """Migraciones de muestra: el template arranca sin ninguna, y así el mecanismo
    (orden, rollback, tablas creadas) queda probado igual."""
    (tmp_path / "2026_01_01_create_items.sql").write_text("CREATE TABLE items (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL);\n")
    (tmp_path / "2026_01_01_create_items.rollback.sql").write_text("DROP TABLE items;\n")
    (tmp_path / "2026_01_02_items_index.sql").write_text("CREATE INDEX items_name_idx ON items (name);\n")
    return tmp_path


@pytest.fixture(params=["project", "sample"])
def migrations_dir(request):
    """Las migraciones del proyecto (migrations/) y las de muestra."""
    if request.param == "project":
        return runner.MIGRATIONS_DIR
    return request.getfixturevalue("sample_migrations_dir")


def test_all_migrations_apply_on_empty_database(empty_database, migrations_dir):
    applied = runner.run_migrations(migrations_dir)

    assert applied == migration_ids(migrations_dir)


def test_migrations_are_idempotent(empty_database, migrations_dir):
    runner.run_migrations(migrations_dir)

    assert runner.run_migrations(migrations_dir) == []


def test_sample_migrations_create_their_tables(empty_database, sample_migrations_dir):
    applied = runner.run_migrations(sample_migrations_dir)

    assert applied == ["2026_01_01_create_items", "2026_01_02_items_index"]
    assert table_exists(empty_database, "items")
    assert table_exists(empty_database, "items_name_idx")


def test_broken_migration_fails_and_leaves_nothing_behind(empty_database, tmp_path):
    (tmp_path / "2026_01_01_broken.sql").write_text(
        "CREATE TABLE half_done (id INT);\n"
        "CREATE TABEL typo (id INT);\n"
    )

    with pytest.raises(psycopg.errors.SyntaxError):
        runner.run_migrations(tmp_path)

    # PostgreSQL tiene DDL transaccional: la migración se deshace entera...
    assert not table_exists(empty_database, "half_done")
    # ...y el lock se libera, así el próximo intento no queda bloqueado.
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT count(*) FROM yoyo_lock").fetchone()[0] == 0


# =============================================================================
# Lock de migraciones (advisory lock). Ver la explicación en migrations/runner.py.
# =============================================================================


def hold_advisory_lock(conninfo):
    """Conexión que retiene el lock de migraciones, como haría otro pod migrando."""
    conn = psycopg.connect(conninfo, autocommit=True)
    assert conn.execute("SELECT pg_try_advisory_lock(%s)", (runner.MIGRATIONS_ADVISORY_LOCK_ID,)).fetchone()[0]
    return conn


def advisory_lock_is_free(conninfo):
    with psycopg.connect(conninfo, autocommit=True) as conn:
        acquired = conn.execute(
            "SELECT pg_try_advisory_lock(%s)", (runner.MIGRATIONS_ADVISORY_LOCK_ID,)
        ).fetchone()[0]
        if acquired:
            conn.execute("SELECT pg_advisory_unlock(%s)", (runner.MIGRATIONS_ADVISORY_LOCK_ID,))
        return acquired


def test_lock_is_released_after_migrating(empty_database):
    runner.run_migrations()

    assert advisory_lock_is_free(empty_database)


def test_session_options_are_applied_to_lock_and_yoyo_connections(empty_database):
    with runner.migrations_lock() as conn:
        assert conn.execute("SHOW tcp_keepalives_idle").fetchone()[0] == "10"
        assert conn.execute("SHOW client_connection_check_interval").fetchone()[0] == "5s"

    backend = get_backend(runner.database_url())
    try:
        assert backend.execute("SHOW client_connection_check_interval").fetchone()[0] == "5s"
    finally:
        backend.connection.close()


def test_stale_yoyo_lock_row_does_not_block_migrations(empty_database):
    runner.run_migrations()  # crea las tablas de yoyo
    with psycopg.connect(empty_database, autocommit=True) as conn:
        # Fila que dejaría un pod muerto a mitad de la migración.
        conn.execute("INSERT INTO yoyo_lock (locked, ctime, pid) VALUES (1, now(), 999999)")

    started = time.monotonic()
    runner.run_migrations()

    # Sin el advisory lock esto esperaría MIGRATIONS_LOCK_TIMEOUT_SECONDS y fallaría.
    assert time.monotonic() - started < 5
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT count(*) FROM yoyo_lock").fetchone()[0] == 0


def test_waits_for_another_process_and_times_out(empty_database, monkeypatch):
    monkeypatch.setattr(runner, "MIGRATIONS_LOCK_TIMEOUT_SECONDS", 2)
    holder = hold_advisory_lock(empty_database)
    try:
        started = time.monotonic()
        with pytest.raises(runner.MigrationsLockTimeout):
            runner.run_migrations()
        assert time.monotonic() - started >= 2
    finally:
        holder.close()


def test_proceeds_as_soon_as_the_other_process_releases_the_lock(empty_database):
    holder = hold_advisory_lock(empty_database)
    result = {}
    worker = threading.Thread(target=lambda: result.setdefault("applied", runner.run_migrations()))
    worker.start()

    time.sleep(1.5)
    assert worker.is_alive()  # esperando al "otro pod"
    holder.close()  # el otro pod termina (o muere): su conexión se cierra
    worker.join(timeout=10)

    assert not worker.is_alive()
    assert result["applied"] == migration_ids(runner.MIGRATIONS_DIR)


SLOW_MIGRATION = '''
import os

from yoyo import step

__depends__ = {"2026_01_01_items"}

# En el proceso que se va a matar, la migración se queda trabada 60 s DESPUÉS de
# tomar el lock de la tabla (ALTER TABLE -> ACCESS EXCLUSIVE sobre items).
steps = [
    step("ALTER TABLE items ADD COLUMN name TEXT"),
    step("SELECT pg_sleep(60)" if os.environ.get("SLOW_MIGRATION") else "SELECT 1"),
]
'''


def test_killed_process_mid_migration_does_not_block_next_deploy(empty_database, tmp_path):
    """Escenario real: un pod muere (SIGKILL) a mitad de una migración.

    El siguiente arranque tiene que encontrarse: el advisory lock libre (la
    conexión murió con el proceso), una fila huérfana en yoyo_lock (break_lock)
    y la sentencia del muerto abortada por client_connection_check_interval
    (si no, esperaría los 60 s del pg_sleep por el lock de la tabla).
    """
    (tmp_path / "2026_01_01_items.sql").write_text("CREATE TABLE items (id INT);\n")
    (tmp_path / "2026_01_02_slow.py").write_text(SLOW_MIGRATION)

    dying_pod = subprocess.Popen(
        [sys.executable, "-c", "import sys; from migrations import runner; runner.run_migrations(sys.argv[1])", str(tmp_path)],
        cwd=ROOT_DIR,
        env={**os.environ, "SLOW_MIGRATION": "1"},
    )
    try:
        # Esperar a que esté dentro del pg_sleep, con el ALTER TABLE ya hecho.
        deadline = time.monotonic() + 30
        with psycopg.connect(empty_database, autocommit=True) as conn:
            while not conn.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE query = 'SELECT pg_sleep(60)' AND state = 'active'"
            ).fetchone()[0]:
                assert time.monotonic() < deadline, "el proceso nunca llegó a la migración lenta"
                time.sleep(0.2)
    finally:
        dying_pod.send_signal(signal.SIGKILL)
        dying_pod.wait()

    started = time.monotonic()
    applied = runner.run_migrations(tmp_path)
    elapsed = time.monotonic() - started

    assert applied == ["2026_01_02_slow"]  # la primera la había confirmado el pod muerto
    assert elapsed < 20, f"tardó {elapsed:.1f} s: algo siguió reteniendo un lock del pod muerto"
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT count(*) FROM yoyo_lock").fetchone()[0] == 0
        columns = [row[0] for row in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'items'"
        )]
        assert "name" in columns

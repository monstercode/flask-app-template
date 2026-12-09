"""Las migraciones se aplican de verdad sobre un PostgreSQL vacío.

Si una migración tiene un error de sintaxis, referencia algo que no existe o
depende de otra mal declarada, estos tests fallan en CI antes del deploy
(donde fallaría el arranque de los pods, porque entrypoint.py migra al arrancar).
"""
import shutil

import psycopg
import pytest
from yoyo import read_migrations

import entrypoint


def migration_ids(migrations_dir):
    return [migration.id for migration in read_migrations(str(migrations_dir))]


def table_exists(conninfo, table):
    with psycopg.connect(conninfo) as conn:
        return conn.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()[0]


@pytest.fixture
def example_migrations_dir(tmp_path):
    """Las migraciones de ejemplo (.sql.example) como .sql, para que no se rompan sin que nadie lo note."""
    for path in entrypoint.MIGRATIONS_DIR.glob("*.sql.example"):
        shutil.copy(path, tmp_path / path.name.removesuffix(".example"))
    return tmp_path


@pytest.fixture(params=["app", "examples"])
def migrations_dir(request):
    if request.param == "app":
        return entrypoint.MIGRATIONS_DIR
    return request.getfixturevalue("example_migrations_dir")


def test_all_migrations_apply_on_empty_database(empty_database, migrations_dir):
    applied = entrypoint.run_migrations(migrations_dir)

    assert applied == migration_ids(migrations_dir)


def test_migrations_are_idempotent(empty_database, migrations_dir):
    entrypoint.run_migrations(migrations_dir)

    assert entrypoint.run_migrations(migrations_dir) == []


def test_example_migrations_create_their_tables(empty_database, example_migrations_dir):
    entrypoint.run_migrations(example_migrations_dir)

    assert table_exists(empty_database, "users")


def test_broken_migration_fails_and_leaves_nothing_behind(empty_database, tmp_path):
    (tmp_path / "0001_broken.sql").write_text(
        "CREATE TABLE half_done (id INT);\n"
        "CREATE TABEL typo (id INT);\n"
    )

    with pytest.raises(psycopg.errors.SyntaxError):
        entrypoint.run_migrations(tmp_path)

    # PostgreSQL tiene DDL transaccional: la migración se deshace entera...
    assert not table_exists(empty_database, "half_done")
    # ...y el lock se libera, así el próximo intento no queda bloqueado.
    with psycopg.connect(empty_database) as conn:
        assert conn.execute("SELECT count(*) FROM yoyo_lock").fetchone()[0] == 0

import pytest

from services.storage.db_postgresql import Postgresql, TransactionError


def test_service_provider_builds_postgresql_singleton(db):
    from app_services import services

    assert isinstance(db, Postgresql)
    assert services.get("storage.postgresql") is db


def test_connection_executes_a_query(db):
    assert db.execute("SELECT 1 AS ok") == [{"ok": 1}]


def test_connects_to_configured_database(db, postgres_env):
    row = db.execute("SELECT current_database() AS dbname, current_user AS username")[0]

    assert row == {"dbname": postgres_env["POSTGRES_DB"], "username": postgres_env["POSTGRES_USER"]}


def test_server_is_postgres_17(db):
    version = db.execute("SHOW server_version")[0]["server_version"]

    assert version.startswith("17")


@pytest.fixture
def probe_table(db):
    db.execute("CREATE TABLE connection_probe (id INT PRIMARY KEY, name TEXT NOT NULL)")
    yield "connection_probe"
    db.execute("DROP TABLE connection_probe")


def test_write_and_read_without_transaction_autocommits(db, probe_table):
    inserted = db.execute(
        "INSERT INTO connection_probe (id, name) VALUES (%(id)s, %(name)s)",
        [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}],
    )

    assert inserted == 2
    assert db.execute("SELECT id, name FROM connection_probe ORDER BY id") == [
        {"id": 1, "name": "a"},
        {"id": 2, "name": "b"},
    ]


def test_transaction_rolls_back_on_error(db, probe_table):
    with pytest.raises(RuntimeError):
        with db.transaction():
            db.execute("INSERT INTO connection_probe (id, name) VALUES (1, 'a')")
            raise RuntimeError("falla a mitad de la transacción")

    assert db.execute("SELECT count(*) AS total FROM connection_probe") == [{"total": 0}]
    assert not db.in_transaction


def test_commit_without_open_transaction_fails(db):
    with pytest.raises(TransactionError):
        db.commit_transaction()

"""Abstracción simple sobre PostgreSQL usando psycopg 3 + psycopg_pool.

Uso básico:

    db = Postgresql(user="app", password="secret", host="localhost", port=5432, dbname="app")

    # Fuera de una transacción, cada execute se confirma (commit) solo.
    rows = db.execute("SELECT * FROM users WHERE id = %(id)s", {"id": 1})
    db.execute("INSERT INTO users (name) VALUES (%(name)s)", [{"name": "a"}, {"name": "b"}])

    # Transacción explícita: todo lo que se ejecute (en el mismo hilo/contexto)
    # entre begin y commit/rollback usa la misma conexión.
    db.begin_transaction()
    try:
        db.execute("UPDATE accounts SET balance = balance - 10 WHERE id = %s", (1,))
        db.execute("UPDATE accounts SET balance = balance + 10 WHERE id = %s", (2,))
        db.commit_transaction()
    except Exception:
        db.rollback_transaction()
        raise

    # O con context manager (commit si sale bien, rollback si hay excepción):
    with db.transaction():
        db.execute(...)

    db.close()
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import Any, Iterator

from psycopg import Connection
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

Params = Mapping[str, Any] | Sequence[Any] | None
ManyParams = list[Mapping[str, Any]] | list[Sequence[Any]]


class TransactionError(RuntimeError):
    """Uso incorrecto de begin/commit/rollback."""


class Postgresql:
    def __init__(
        self,
        user: str,
        password: str,
        host: str = "localhost",
        port: int = 5432,
        dbname: str = "postgres",
        min_size: int = 1,
        max_size: int = 10,
        **conn_kwargs: Any,
    ) -> None:
        conninfo = make_conninfo(
            user=user, password=password, host=host, port=port, dbname=dbname, **conn_kwargs
        )
        self._pool = ConnectionPool(
            conninfo,
            min_size=min_size,
            max_size=max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        # Conexión de la transacción en curso. Es por contexto (hilo / tarea),
        # así dos hilos pueden tener cada uno su propia transacción sin pisarse.
        self._tx_conn: ContextVar[Connection | None] = ContextVar(
            f"pg_tx_conn_{id(self)}", default=None
        )

    # ------------------------------------------------------------------ queries

    def execute(self, query: str, params: Params | ManyParams = None) -> list[dict[str, Any]] | int:
        """Ejecuta una query.

        - `params` dict o tupla  -> execute simple.
        - `params` lista de dicts/tuplas -> executemany.

        Devuelve las filas (lista de dicts) si la query retorna resultados
        (SELECT, ... RETURNING), si no, la cantidad de filas afectadas.

        Si hay una transacción abierta en este contexto, se ejecuta dentro de
        ella y NO se hace commit. Si no, se hace commit automáticamente
        (o rollback si falla).
        """
        # Una lista de dicts/tuplas/listas se interpreta como executemany.
        # Para un execute simple con parámetros posicionales usá una tupla.
        is_many = (
            isinstance(params, list)
            and len(params) > 0
            and all(isinstance(p, (Mapping, tuple, list)) for p in params)
        )

        # En transacción: usamos su conexión sin tocar commit/rollback.
        # Fuera de transacción: pool.connection() hace commit al salir
        # (o rollback si hay excepción).
        tx_conn = self._tx_conn.get()
        conn_ctx = nullcontext(tx_conn) if tx_conn is not None else self._pool.connection()

        with conn_ctx as conn, conn.cursor() as cur:
            if is_many:
                cur.executemany(query, params)
            else:
                cur.execute(query, params)
            if cur.description is not None:
                return cur.fetchall()
            return cur.rowcount

    # ------------------------------------------------------------- transactions

    @property
    def in_transaction(self) -> bool:
        return self._tx_conn.get() is not None

    def begin_transaction(self) -> None:
        """Toma una conexión del pool y la reserva hasta commit/rollback."""
        if self._tx_conn.get() is not None:
            raise TransactionError("Ya hay una transacción abierta en este contexto")
        # Las conexiones del pool no están en autocommit: psycopg emite el BEGIN
        # automáticamente en la primera query y lo mantiene abierto hasta
        # commit()/rollback().
        self._tx_conn.set(self._pool.getconn())

    def commit_transaction(self) -> None:
        conn = self._take_tx_conn()
        try:
            conn.commit()
        finally:
            self._pool.putconn(conn)

    def rollback_transaction(self) -> None:
        conn = self._take_tx_conn()
        try:
            conn.rollback()
        finally:
            self._pool.putconn(conn)

    def _take_tx_conn(self) -> Connection:
        conn = self._tx_conn.get()
        if conn is None:
            raise TransactionError("No hay ninguna transacción abierta en este contexto")
        self._tx_conn.set(None)
        return conn

    @contextmanager
    def transaction(self) -> Iterator[Postgresql]:
        """Atajo: commit si el bloque termina bien, rollback si lanza excepción."""
        self.begin_transaction()
        try:
            yield self
        except BaseException:
            self.rollback_transaction()
            raise
        else:
            self.commit_transaction()

    # ------------------------------------------------------------------ cleanup

    def close(self) -> None:
        conn = self._tx_conn.get()
        if conn is not None:
            self.rollback_transaction()
        self._pool.close()

    def __enter__(self) -> Postgresql:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

"""Run model-written SQL against a read-only copy of one tenant's rows."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from guardrails.authz import AccessDenied
from guardrails.tenancy import current_context, get_tenant_source
from utils import db_utils

_ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}
_ALLOWED_PRAGMAS = {"table_info", "table_xinfo"}


def _caller():
    context = current_context()
    source = get_tenant_source(context.tenant_id) if context else None
    if source is None:
        raise AccessDenied("unknown_tenant")
    return context.tenant_id, source


def _open_source(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)


def _table_sql(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='employees'").fetchone()
    return row[0] if row else None


def _tenant_copy(tenant_id: str, source) -> sqlite3.Connection:
    origin = _open_source(source.path())
    copy = sqlite3.connect(":memory:")
    try:
        table_sql = _table_sql(origin)
        if table_sql is None:
            raise sqlite3.OperationalError("no such table: employees")
        copy.execute(table_sql)
        if source.partitioned:
            rows = origin.execute("SELECT * FROM employees WHERE tenant_id = ?", (tenant_id,))
        else:
            rows = origin.execute("SELECT * FROM employees")
        marks = ", ".join("?" * len(rows.description))
        copy.executemany(f"INSERT INTO employees VALUES ({marks})", rows.fetchall())
        copy.commit()
        return copy
    except BaseException:
        copy.close()
        raise
    finally:
        origin.close()


def run_tenant_query(sql: str) -> str:
    tenant_id, source = _caller()
    if not os.path.exists(source.path()):
        return "Error: Database not found. Run 'python seed_db.py' first."

    denied: list[str] = []

    def authorizer(action, arg1, arg2, db_name, trigger):
        if action in _ALLOWED_ACTIONS:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_PRAGMA and arg1 in _ALLOWED_PRAGMAS:
            return sqlite3.SQLITE_OK
        denied.append(str(action))
        return sqlite3.SQLITE_DENY

    conn = None
    try:
        conn = _tenant_copy(tenant_id, source)
        conn.set_authorizer(authorizer)
        result = conn.execute(sql)
        rows = result.fetchall()
        columns = [desc[0] for desc in result.description or []]
    except sqlite3.Error as exc:
        if denied:
            raise AccessDenied("sql_action_not_allowed") from exc
        return f"SQL Error: {exc}"
    finally:
        if conn is not None:
            conn.close()
    return db_utils.format_rows(columns, rows)


def get_tenant_schema() -> str:
    _, source = _caller()
    if not os.path.exists(source.path()):
        return "Database not found. Run python seed_db.py first."
    try:
        conn = _open_source(source.path())
        try:
            table_sql = _table_sql(conn)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return f"Error reading schema: {exc}"
    return f"Table: employees\n{table_sql}" if table_sql else "Table 'employees' not found."

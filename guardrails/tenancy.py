"""Tenant and user context carried through a run, and the tenant registry."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator

from utils import db_utils

DEFAULT_TENANT = "default"
DEFAULT_USER = "local"

ALL_SCOPES = frozenset({"workforce:read", "schema:read", "web:search", "calc:run"})


@dataclass(frozen=True)
class TenantContext:
    """Who is calling. Set by the host application, never by the model."""

    tenant_id: str
    user_id: str
    scopes: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "scopes", frozenset(self.scopes))


@dataclass(frozen=True)
class TenantSource:
    """Where a tenant's rows live.

    With partitioned=True the employees table has a tenant_id column and the
    tenant owns only matching rows. Otherwise the tenant owns the whole file.
    """

    db_path: str | None = None
    partitioned: bool = False

    def path(self) -> str:
        return self.db_path or db_utils.DB_PATH


_tenants: dict[str, TenantSource] = {DEFAULT_TENANT: TenantSource()}

_context_var: ContextVar[TenantContext | None] = ContextVar("tenant_context", default=None)


def register_tenant(tenant_id: str, db_path: str, *, partitioned: bool = True) -> None:
    if not tenant_id:
        raise ValueError("tenant_id must not be empty")
    _tenants[tenant_id] = TenantSource(os.path.abspath(db_path), partitioned)


def unregister_tenant(tenant_id: str) -> None:
    if tenant_id != DEFAULT_TENANT:
        _tenants.pop(tenant_id, None)


def load_tenants(db_path: str) -> list[str]:
    """Register every tenant_id found in a shared employees table."""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT tenant_id FROM employees").fetchall()
    finally:
        conn.close()
    found = [str(row[0]) for row in rows if row[0] and str(row[0]) != DEFAULT_TENANT]
    for tenant_id in found:
        register_tenant(tenant_id, db_path, partitioned=True)
    return found


def get_tenant_source(tenant_id: str) -> TenantSource | None:
    return _tenants.get(tenant_id)


def known_tenants() -> list[str]:
    return list(_tenants)


def default_context() -> TenantContext:
    """Identity used when the host passes none. Configured through the environment."""
    tenant_id = os.getenv("WORKFORCE_TENANT_ID", "").strip() or DEFAULT_TENANT
    user_id = os.getenv("WORKFORCE_USER_ID", "").strip() or DEFAULT_USER
    raw_scopes = os.getenv("WORKFORCE_SCOPES")
    if raw_scopes is None:
        scopes = ALL_SCOPES
    else:
        scopes = frozenset(item.strip() for item in raw_scopes.split(",") if item.strip())
    return TenantContext(tenant_id, user_id, scopes)


def current_context() -> TenantContext | None:
    return _context_var.get()


@contextmanager
def tenant_scope(context: TenantContext | None) -> Iterator[TenantContext | None]:
    token = _context_var.set(context)
    try:
        yield context
    finally:
        _context_var.reset(token)

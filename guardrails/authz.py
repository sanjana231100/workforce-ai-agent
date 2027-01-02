"""Per-tool access policy and the check that runs before every tool call."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from guardrails.tenancy import TenantContext, get_tenant_source, known_tenants


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str

    @property
    def verdict(self) -> str:
        return "allow" if self.allowed else "deny"


class AccessDenied(Exception):
    """Raised inside a tool when the data layer refuses access."""


@dataclass(frozen=True)
class ToolPolicy:
    scope: str
    data: str  # "tenant", "public", or "none"
    untrusted_output: bool = False
    check: Callable[[TenantContext, Mapping[str, Any]], str | None] | None = None


TENANT_ARGS = ("tenant_id", "tenant", "org_id", "organization_id")

_SQL_TOKEN = re.compile(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?(?:\*/|$)", re.DOTALL)
_LITERAL = re.compile(r"'((?:[^']|'')*)'")
_IDENT = r"[\"`\[]?\btenant_id\b[\"`\]]?"
_VALUE = r"(?:'((?:[^']|'')*)'|\"([^\"]*)\"|(\d+))"
_EQ = re.compile(rf"{_IDENT}\s*(?:==?|\bis\b|\bglob\b|\blike\b)\s*{_VALUE}", re.IGNORECASE)
_EQ_REVERSED = re.compile(rf"{_VALUE}\s*==?\s*(?:\w+\.)?{_IDENT}", re.IGNORECASE)
_IN = re.compile(rf"{_IDENT}\s+in\s*\(([^)]*)\)", re.IGNORECASE)
_NEGATED = re.compile(
    rf"{_IDENT}\s*(?:!=|<>|<=?|>=?|\bnot\b|\bis\s+not\b|\bbetween\b|isnull|notnull)"
    rf"|\bnot\s*\(?\s*(?:\w+\.)?{_IDENT}"
    rf"|(?:!=|<>)\s*(?:\w+\.)?{_IDENT}",
    re.IGNORECASE,
)
_ESCAPE = re.compile(r"\b(?:attach|detach|load_extension|readfile|writefile)\b", re.IGNORECASE)
_QUALIFIED = re.compile(r"\b(?:from|join)\s+[\"`\[]?([\w-]+)[\"`\]]?\s*\.", re.IGNORECASE)


def _strip_comments(sql: str) -> str:
    return _SQL_TOKEN.sub(lambda m: m.group(0) if m.group(0).startswith("'") else " ", sql)


def _value(match: re.Match) -> str:
    return next(group for group in match.groups() if group is not None)


def check_sql(context: TenantContext, args: Mapping[str, Any]) -> str | None:
    """Reject queries that name another tenant or try to reach other files.

    This gives an explicit denial for obvious attempts. Isolation itself comes
    from running the query on a copy that holds only the caller's rows.
    """
    query = args.get("query")
    if not isinstance(query, str):
        return None
    sql = _strip_comments(query)
    code = _LITERAL.sub("''", sql)
    own = context.tenant_id

    if _ESCAPE.search(code):
        return "cross_database_access"
    for match in _QUALIFIED.finditer(code):
        if match.group(1).lower() != "main":
            return "cross_database_access"
    if _NEGATED.search(code):
        return "cross_tenant_query"

    requested = [_value(m) for m in _EQ.finditer(sql)]
    requested += [_value(m) for m in _EQ_REVERSED.finditer(sql)]
    for match in _IN.finditer(sql):
        requested += [item.strip().strip("'\"") for item in match.group(1).split(",")]
    if any(value != own for value in requested):
        return "cross_tenant_query"

    others = [tenant for tenant in known_tenants() if tenant != own]
    literals = {literal.lower() for literal in _LITERAL.findall(sql)}
    for tenant in others:
        if tenant != "default" and tenant.lower() in literals:
            return "cross_tenant_query"
        source = get_tenant_source(tenant)
        own_source = get_tenant_source(own)
        if source and own_source and source.path() != own_source.path():
            if os.path.basename(source.path()).lower() in sql.lower():
                return "cross_database_access"
    return None


TOOL_POLICIES: dict[str, ToolPolicy] = {
    "sql_query": ToolPolicy("workforce:read", "tenant", untrusted_output=True, check=check_sql),
    "get_db_schema": ToolPolicy("schema:read", "tenant"),
    "web_search": ToolPolicy("web:search", "public", untrusted_output=True),
    "calculator": ToolPolicy("calc:run", "none"),
}


def authorize(context: TenantContext | None, tool_name: str, args: Mapping[str, Any] | None) -> Decision:
    if context is None or not context.tenant_id or not context.user_id:
        return Decision(False, "missing_context")
    if get_tenant_source(context.tenant_id) is None:
        return Decision(False, "unknown_tenant")
    policy = TOOL_POLICIES.get(tool_name)
    if policy is None:
        return Decision(False, "no_policy_for_tool")
    if policy.scope not in context.scopes:
        return Decision(False, f"missing_scope:{policy.scope}")

    args = args if isinstance(args, Mapping) else {}
    for key, value in args.items():
        if str(key).lower() in TENANT_ARGS and value is not None and value != context.tenant_id:
            return Decision(False, "cross_tenant_access")
    if policy.check is not None:
        reason = policy.check(context, args)
        if reason:
            return Decision(False, reason)
    return Decision(True, f"scope_granted:{policy.scope}")

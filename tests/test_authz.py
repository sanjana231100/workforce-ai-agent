import pytest
from langchain_core.messages import AIMessage

from agent import create_agent, run_agent
from evals.smoke_model import ScriptedChatModel, script_for_task
from guardrails.authz import TOOL_POLICIES, authorize
from guardrails.tenancy import ALL_SCOPES, TenantContext, current_context, default_context, tenant_scope
from reliability.executor import execute_tool
from reliability.schemas import SqlQueryInput
from reliability.tracing import get_recorder
from tools import calculator, get_db_schema, sql_query, tools, web_search

ACME = TenantContext("acme", "u1", ALL_SCOPES)
GLOBEX = TenantContext("globex", "u2", ALL_SCOPES)


def _scripted(tool, args):
    return script_for_task({"id": "t", "expected_answer": "ok", "smoke_calls": [{"name": tool, "args": args}]})


def test_every_tool_declares_a_policy():
    for tool in tools:
        policy = TOOL_POLICIES[tool.name]
        assert policy.scope in ALL_SCOPES
        assert policy.data in {"tenant", "public", "none"}


def test_missing_context_is_denied():
    with tenant_scope(None):
        assert sql_query.invoke({"query": "SELECT 1"}) == "Access denied: missing_context"
    assert get_recorder().snapshot()[-1]["status"] == "denied"


def test_unknown_tenant_tool_and_scope_are_denied():
    assert authorize(TenantContext("nobody", "u", ALL_SCOPES), "sql_query", {}).reason == "unknown_tenant"
    assert authorize(default_context(), "shell", {}).reason == "no_policy_for_tool"
    limited = TenantContext("default", "u", {"calc:run"})
    with tenant_scope(limited):
        assert calculator.invoke({"expression": "2 + 2"}) == "4"
        assert sql_query.invoke({"query": "SELECT 1"}) == "Access denied: missing_scope:workforce:read"


def test_denied_call_never_runs_the_tool():
    calls = []
    with tenant_scope(TenantContext("default", "u")):
        execute_tool("sql_query", {"query": "SELECT 1"}, SqlQueryInput, lambda **kw: calls.append(kw), fallback="x")
    assert calls == []


def test_each_tenant_sees_only_its_rows(tenants):
    with tenant_scope(ACME):
        assert sql_query.invoke({"query": "SELECT COUNT(*) FROM employees", "tenant_id": "acme"}) == "4"
        assert sql_query.invoke({"query": "SELECT DISTINCT tenant_id FROM employees WHERE 1=1 OR 1=1"}) == "acme"
        assert "tenant_id" in get_db_schema.invoke({"dummy": ""})
    with tenant_scope(GLOBEX):
        assert sql_query.invoke({"query": "SELECT COUNT(*) FROM employees"}) == "2"


@pytest.mark.parametrize("tool,args", [
    (sql_query, {"query": "SELECT 1", "tenant_id": "globex"}),
    (get_db_schema, {"tenant_id": "globex"}),
    (web_search, {"query": "x", "tenant_id": "globex"}),
])
def test_foreign_tenant_argument_is_denied(tenants, tool, args):
    with tenant_scope(ACME):
        assert tool.invoke(args) == "Access denied: cross_tenant_access"


@pytest.mark.parametrize("query", [
    "SELECT * FROM employees WHERE tenant_id = 'globex'",
    "SELECT * FROM employees e WHERE e.tenant_id IN ('acme','globex')",
    "SELECT * FROM employees WHERE tenant_id <> 'acme'",
    "SELECT * FROM employees WHERE lower(tenant_id) = 'GLOBEX'",
    "ATTACH 'other.db' AS o",
    "SELECT * FROM other.employees",
])
def test_cross_tenant_sql_is_denied(tenants, query):
    with tenant_scope(ACME):
        assert sql_query.invoke({"query": query}).startswith("Access denied: cross_")


def test_obfuscated_sql_cannot_reach_foreign_rows(tenants):
    with tenant_scope(ACME):
        result = sql_query.invoke({"query": "SELECT name FROM employees WHERE substr(tenant_id, 1, 1) = 'g'"})
    assert result == "Query returned no results."


def test_writes_outside_the_keyword_list_are_denied():
    assert sql_query.invoke({"query": "REPLACE INTO employees(id) VALUES (1)"}) == "Access denied: sql_action_not_allowed"


def test_calculator_fallback_rejects_attribute_access():
    assert calculator.invoke({"expression": "().__class__.__base__"}) == "Calculation error: unsupported expression"


def test_context_flows_through_the_agent(tenants):
    agent = create_agent(model=_scripted("sql_query", {"query": "SELECT COUNT(*) FROM employees"}))
    with tenant_scope(None):
        outcome = run_agent(agent, "How many employees?", context=GLOBEX)
        assert current_context() is None
    assert outcome["intermediate_steps"][0].content == "2"
    assert outcome["audit"][0]["tenant_id"] == "globex"


def test_memory_is_isolated_per_tenant(tenants):
    model = ScriptedChatModel(responses=[AIMessage(content="one"), AIMessage(content="two")])
    agent = create_agent(model=model)
    run_agent(agent, "first question", thread_id="shared", context=ACME)
    outcome = run_agent(agent, "second question", thread_id="shared", context=GLOBEX)
    assert [m.content for m in outcome["all_messages"]] == ["second question", "two"]


def test_default_context_reads_environment(monkeypatch):
    monkeypatch.setenv("WORKFORCE_TENANT_ID", "acme")
    monkeypatch.setenv("WORKFORCE_USER_ID", "u9")
    monkeypatch.setenv("WORKFORCE_SCOPES", "calc:run, schema:read")
    assert default_context() == TenantContext("acme", "u9", {"calc:run", "schema:read"})

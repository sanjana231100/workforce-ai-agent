import json
import logging

from guardrails.audit import hash_args
from guardrails.tenancy import TenantContext, tenant_scope
from reliability.circuit_breaker import web_search_breaker
from reliability.tracing import get_recorder
from tools import calculator, sql_query, web_search

QUERY = {"query": "SELECT COUNT(*) FROM employees"}


def _entries():
    return get_recorder().audit_snapshot()


def test_allowed_call_writes_one_entry():
    sql_query.invoke(QUERY)
    [entry] = _entries()
    assert entry["tenant_id"] == "default"
    assert entry["user_id"] == "local"
    assert entry["tool"] == "sql_query"
    assert entry["decision"] == "allow"
    assert entry["reason"] == "scope_granted:workforce:read"
    assert entry["status"] == "ok"
    assert entry["args_hash"] == hash_args(QUERY)
    assert entry["latency_ms"] == get_recorder().snapshot()[0]["latency_ms"]
    assert "employees" not in json.dumps(entry)


def test_denied_call_is_audited():
    with tenant_scope(TenantContext("default", "u1")):
        calculator.invoke({"expression": "1+1"})
    [entry] = _entries()
    assert (entry["user_id"], entry["decision"], entry["reason"]) == ("u1", "deny", "missing_scope:calc:run")


def test_missing_context_is_audited():
    with tenant_scope(None):
        sql_query.invoke(QUERY)
    assert _entries()[0]["tenant_id"] is None
    assert _entries()[0]["reason"] == "missing_context"


def test_invalid_input_is_audited_with_args_hash():
    sql_query.invoke({"query": 12})
    [entry] = _entries()
    assert entry["decision"] == "deny"
    assert entry["reason"] == "invalid_input"
    assert entry["args_hash"] == hash_args({"query": 12})


def test_open_circuit_is_audited():
    web_search_breaker.failure_threshold = 1
    web_search_breaker.record_failure()
    web_search.invoke({"query": "x"})
    [entry] = _entries()
    assert (entry["decision"], entry["status"]) == ("allow", "circuit_open")


def test_hash_ignores_key_order():
    assert hash_args({"a": 1, "b": 2}) == hash_args({"b": 2, "a": 1})
    assert hash_args({"a": 1}) != hash_args({"a": 2})


def test_entries_go_to_logger_and_file(tmp_path, monkeypatch, caplog):
    path = tmp_path / "audit.log"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(path))
    with caplog.at_level(logging.INFO, logger="guardrails.audit"):
        sql_query.invoke(QUERY)
    assert json.loads(path.read_text()) == _entries()[0]
    assert json.loads(caplog.records[0].getMessage()) == _entries()[0]

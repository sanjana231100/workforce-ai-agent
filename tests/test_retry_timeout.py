import time

from reliability.circuit_breaker import CircuitBreaker
from reliability.executor import TransientToolError, configure_runtime, execute_tool
from reliability.schemas import SqlQueryInput, WebSearchInput
from reliability.tracing import get_recorder
from tools import sql_query, web_search


def test_timeout_returns_fallback_and_records_status():
    configure_runtime(timeouts={"sql_query": 0.05}, backoff_base=0, max_retries=0)

    def slow_query(query: str) -> str:
        time.sleep(0.2)
        return "late"

    result = execute_tool(
        "sql_query",
        {"query": "SELECT 1"},
        SqlQueryInput,
        slow_query,
        fallback="SQL Error: query failed after retries.",
        retry=False,
    )
    assert result == "SQL Error: query failed after retries."
    step = get_recorder().snapshot()[-1]
    assert step["status"] == "timeout"
    assert step["retry_count"] == 0


def test_transient_failure_is_retried_then_succeeds():
    configure_runtime(backoff_base=0, max_retries=2)
    calls = {"n": 0}

    def flaky(query: str) -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientToolError("temporarily unavailable")
        return "ok"

    result = execute_tool(
        "web_search",
        {"query": "workforce"},
        WebSearchInput,
        flaky,
        fallback="Search error: web search is temporarily unavailable.",
        circuit=CircuitBreaker("test-search"),
    )
    assert result == "ok"
    step = get_recorder().snapshot()[-1]
    assert step["status"] == "ok"
    assert step["retry_count"] == 2
    assert calls["n"] == 3


def test_exhausted_retries_use_fallback():
    configure_runtime(backoff_base=0, max_retries=2)

    def always_fail(query: str) -> str:
        raise TransientToolError("timeout talking to search")

    result = execute_tool(
        "web_search",
        {"query": "workforce"},
        WebSearchInput,
        always_fail,
        fallback="Search error: web search is temporarily unavailable.",
        circuit=CircuitBreaker("test-search"),
    )
    assert result == "Search error: web search is temporarily unavailable."
    step = get_recorder().snapshot()[-1]
    assert step["status"] == "error"
    assert step["retry_count"] == 2


def test_non_transient_sql_error_is_not_retried():
    result = sql_query.invoke({"query": "SELECT not_a_column FROM employees"})
    assert result.startswith("SQL Error:")
    step = get_recorder().snapshot()[-1]
    assert step["retry_count"] == 0
    assert step["status"] == "ok"


def test_web_search_tool_retries_then_falls_back(monkeypatch):
    configure_runtime(backoff_base=0, max_retries=1)
    calls = {"n": 0}

    def boom(query):
        calls["n"] += 1
        raise ConnectionError("connection reset")

    monkeypatch.setattr("tools.search", type("FakeSearch", (), {"run": staticmethod(boom)})())
    result = web_search.invoke({"query": "salary trends"})
    assert result == "Search error: web search is temporarily unavailable."
    assert calls["n"] == 2
    step = get_recorder().snapshot()[-1]
    assert step["retry_count"] == 1

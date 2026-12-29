from reliability.circuit_breaker import CircuitBreaker, web_search_breaker
from reliability.executor import TransientToolError, configure_runtime, execute_tool
from reliability.schemas import WebSearchInput
from reliability.tracing import get_recorder
from tools import web_search


def test_circuit_opens_after_consecutive_failures():
    clock = {"now": 0.0}
    breaker = CircuitBreaker(
        "web_search",
        failure_threshold=2,
        recovery_timeout=10,
        clock=lambda: clock["now"],
    )
    breaker.record_failure()
    assert breaker.allow() is True
    breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.allow() is False
    clock["now"] = 10
    assert breaker.allow() is True
    assert breaker.state == "half_open"
    breaker.record_success()
    assert breaker.state == "closed"


def test_open_circuit_short_circuits_web_search(monkeypatch):
    configure_runtime(backoff_base=0, max_retries=0)
    web_search_breaker.failure_threshold = 1

    def boom(query):
        raise TransientToolError("down")

    monkeypatch.setattr("tools.search", type("FakeSearch", (), {"run": staticmethod(boom)})())
    first = web_search.invoke({"query": "one"})
    second = web_search.invoke({"query": "two"})
    assert first == "Search error: web search is temporarily unavailable."
    assert second == "Search error: web search is temporarily unavailable."
    statuses = [step["status"] for step in get_recorder().snapshot()]
    assert statuses[-1] == "circuit_open"


def test_execute_tool_records_circuit_open_without_calling_fn():
    breaker = CircuitBreaker("web_search", failure_threshold=1, recovery_timeout=30)
    breaker.record_failure()
    called = {"n": 0}

    def should_not_run(query: str) -> str:
        called["n"] += 1
        return "nope"

    result = execute_tool(
        "web_search",
        {"query": "hello"},
        WebSearchInput,
        should_not_run,
        fallback="Search error: web search is temporarily unavailable.",
        circuit=breaker,
    )
    assert called["n"] == 0
    assert result.startswith("Search error:")
    assert get_recorder().snapshot()[-1]["status"] == "circuit_open"

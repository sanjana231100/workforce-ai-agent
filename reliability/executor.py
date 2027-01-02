"""Authorize, validate, time out, retry, trace, and audit tool calls."""

from __future__ import annotations

import contextvars
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from guardrails.audit import record_audit
from guardrails.authz import TOOL_POLICIES, AccessDenied, Decision, authorize
from guardrails.injection import TOOL_OUTPUT, scan
from guardrails.tenancy import TenantContext, current_context
from reliability.circuit_breaker import CircuitBreaker, web_search_breaker
from reliability.tracing import get_recorder, redact

DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_BASE = 0.2

TOOL_TIMEOUTS = {
    "web_search": 12.0,
    "sql_query": 5.0,
    "get_db_schema": 5.0,
    "calculator": 3.0,
}

# Read-only tools. Retries cannot duplicate writes, so no idempotency keys.
RETRYABLE_TOOLS = {"web_search", "sql_query", "get_db_schema"}

_runtime = {
    "max_retries": DEFAULT_MAX_RETRIES,
    "backoff_base": DEFAULT_BACKOFF_BASE,
    "timeouts": dict(TOOL_TIMEOUTS),
    "sleep": time.sleep,
}


class TransientToolError(Exception):
    """A tool failure that is worth retrying."""


def configure_runtime(**kwargs: Any) -> None:
    _runtime.update(kwargs)


def reset_reliability_state() -> None:
    configure_runtime(
        max_retries=DEFAULT_MAX_RETRIES,
        backoff_base=DEFAULT_BACKOFF_BASE,
        timeouts=dict(TOOL_TIMEOUTS),
        sleep=time.sleep,
    )
    web_search_breaker.reset()
    web_search_breaker.failure_threshold = 3
    web_search_breaker.recovery_timeout = 30.0
    get_recorder().reset()


def format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err.get("loc", ())) or "input"
        parts.append(f"{loc}: {err.get('msg', 'invalid value')}")
    detail = "; ".join(parts) if parts else str(exc)
    return f"Invalid tool input: {detail}"


def _is_transient(tool_name: str, exc: BaseException) -> bool:
    if tool_name not in RETRYABLE_TOOLS:
        return False
    if isinstance(exc, (TimeoutError, TransientToolError, ConnectionError, OSError)):
        return True
    if isinstance(exc, sqlite3.OperationalError):
        message = str(exc).lower()
        return "locked" in message or "busy" in message or "timeout" in message
    text = str(exc).lower()
    needles = ("timeout", "timed out", "temporarily", "rate limit", "429", "503", "connection")
    return any(needle in text for needle in needles)


def _run_with_timeout(fn: Callable[[], Any], timeout: float) -> Any:
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(contextvars.copy_context().run, fn)
        try:
            return future.result(timeout=timeout)
        except FuturesTimeoutError as exc:
            raise TimeoutError(f"timed out after {timeout:.2f}s") from exc


def execute_tool(
    tool_name: str,
    raw_args: dict[str, Any] | None,
    schema: type[BaseModel],
    fn: Callable[..., Any],
    *,
    fallback: str,
    circuit: CircuitBreaker | None = None,
    retry: bool | None = None,
) -> str:
    """Run one tool call with authorization, validation, timeout, retries, and tracing."""
    recorder = get_recorder()
    started = time.perf_counter()
    retry_count = 0
    status = "ok"
    result = fallback
    error_text = None
    args = raw_args or {}

    context = current_context()
    decision = authorize(context, tool_name, args)

    def finish(status: str, error_text: str | None = None) -> None:
        latency_ms = _record(recorder, tool_name, started, status, retry_count, error_text)
        record_audit(context, tool_name, args, decision, latency_ms, status)

    if not decision.allowed:
        finish("denied", decision.reason)
        return _denied(decision)

    try:
        validated = schema.model_validate(args)
    except ValidationError as exc:
        status = "invalid_input"
        result = format_validation_error(exc)
        decision = Decision(False, "invalid_input")
        finish(status, result)
        return result

    if circuit is not None and not circuit.allow():
        finish("circuit_open", "circuit open")
        return fallback

    should_retry = tool_name in RETRYABLE_TOOLS if retry is None else retry
    max_retries = int(_runtime["max_retries"]) if should_retry else 0
    timeout = float(_runtime["timeouts"].get(tool_name, 5.0))
    payload = validated.model_dump()
    # The tenant always comes from the bound context.
    payload.pop("tenant_id", None)

    last_exc: BaseException | None = None
    for attempt in range(max_retries + 1):
        try:
            result = str(_run_with_timeout(lambda: fn(**payload), timeout))
            if circuit is not None:
                circuit.record_success()
            status = "ok"
            last_exc = None
            break
        except AccessDenied as exc:
            decision = Decision(False, str(exc))
            finish("denied", decision.reason)
            return _denied(decision)
        except Exception as exc:  # noqa: BLE001 - tool boundary must not crash the run
            last_exc = exc
            transient = isinstance(exc, TimeoutError) or _is_transient(tool_name, exc)
            if transient and attempt < max_retries:
                retry_count += 1
                delay = float(_runtime["backoff_base"]) * (2 ** attempt)
                if delay > 0:
                    _runtime["sleep"](delay)
                continue
            if isinstance(exc, TimeoutError):
                status = "timeout"
            else:
                status = "error"
            error_text = str(exc)
            result = fallback if fallback else f"{tool_name} error: {exc}"
            break

    if last_exc is not None and circuit is not None:
        circuit.record_failure()

    if status == "ok" and TOOL_POLICIES[tool_name].untrusted_output:
        verdict = scan(result, TOOL_OUTPUT)
        if not verdict.allowed:
            decision = verdict
            finish("blocked_output", decision.reason)
            return f"Blocked: {tool_name} output withheld ({decision.reason})."

    finish(status, error_text)
    return result


def _denied(decision: Decision) -> str:
    return f"Access denied: {decision.reason}"


def record_validation_failure(tool_name: str, error: Any, raw_args: Any = None) -> str:
    """Record a schema rejection that happened before the tool body ran."""
    started = time.perf_counter()
    context: TenantContext | None = current_context()
    decision = authorize(context, tool_name, raw_args)
    if not decision.allowed:
        latency_ms = _record(get_recorder(), tool_name, started, "denied", 0, decision.reason)
        record_audit(context, tool_name, raw_args, decision, latency_ms, "denied")
        return _denied(decision)

    if isinstance(error, ValidationError):
        message = format_validation_error(error)
    else:
        message = error if isinstance(error, str) else str(error)
        if not str(message).startswith("Invalid tool input:"):
            message = f"Invalid tool input: {message}"
    latency_ms = _record(get_recorder(), tool_name, started, "invalid_input", 0, message)
    record_audit(context, tool_name, raw_args, Decision(False, "invalid_input"), latency_ms, "invalid_input")
    return message


def _record(
    recorder,
    tool_name: str,
    started: float,
    status: str,
    retry_count: int,
    error_text: str | None,
) -> float:
    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    step = {
        "tool_name": tool_name,
        "latency_ms": latency_ms,
        "status": status,
        "retry_count": retry_count,
        "token_usage": "missing",
    }
    if error_text:
        step["error"] = error_text
    recorder.record(redact(step))
    return latency_ms

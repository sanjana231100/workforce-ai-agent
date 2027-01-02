"""Structured per-step traces for tool calls."""

from __future__ import annotations

import os
import re
from contextvars import ContextVar
from typing import Any

SECRET_KEY_RE = re.compile(
    r"^(api[_-]?key|authorization|password|secret|access[_-]?token|refresh[_-]?token|groq_api_key|openai_api_key)$",
    re.IGNORECASE,
)

_recorder_var: ContextVar["TraceRecorder | None"] = ContextVar(
    "trace_recorder", default=None
)


def _secret_values() -> list[str]:
    values = []
    for name in ("GROQ_API_KEY", "OPENAI_API_KEY"):
        value = os.getenv(name, "").strip()
        if value:
            values.append(value)
    return values


def redact(value: Any) -> Any:
    """Remove secret-looking fields and known secret values from trace data."""
    secrets = _secret_values()

    def _clean(item: Any) -> Any:
        if isinstance(item, dict):
            cleaned = {}
            for key, nested in item.items():
                if SECRET_KEY_RE.search(str(key)):
                    cleaned[key] = "[redacted]"
                else:
                    cleaned[key] = _clean(nested)
            return cleaned
        if isinstance(item, list):
            return [_clean(nested) for nested in item]
        if isinstance(item, str):
            text = item
            for secret in secrets:
                if secret and secret in text:
                    text = text.replace(secret, "[redacted]")
            return text
        return item

    return _clean(value)


def extract_token_usage(message: Any) -> dict[str, int] | str:
    """Return token counts from a model message, or 'missing' when unreported."""
    usage = getattr(message, "usage_metadata", None)
    if isinstance(usage, dict) and usage:
        parsed = _normalize_usage(usage)
        if parsed:
            return parsed

    metadata = getattr(message, "response_metadata", None) or {}
    if isinstance(metadata, dict):
        for key in ("token_usage", "usage", "tokenUsage"):
            candidate = metadata.get(key)
            if isinstance(candidate, dict) and candidate:
                parsed = _normalize_usage(candidate)
                if parsed:
                    return parsed
    return "missing"


def _normalize_usage(usage: dict[str, Any]) -> dict[str, int] | None:
    mapping = {
        "input_tokens": ("input_tokens", "prompt_tokens", "inputTokens"),
        "output_tokens": ("output_tokens", "completion_tokens", "outputTokens"),
        "total_tokens": ("total_tokens", "totalTokens"),
    }
    parsed: dict[str, int] = {}
    for dest, keys in mapping.items():
        for key in keys:
            value = usage.get(key)
            if isinstance(value, (int, float)):
                parsed[dest] = int(value)
                break
    if not parsed:
        return None
    if "total_tokens" not in parsed and "input_tokens" in parsed and "output_tokens" in parsed:
        parsed["total_tokens"] = parsed["input_tokens"] + parsed["output_tokens"]
    return parsed


class TraceRecorder:
    """Collects structured tool-call traces for one agent run."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []
        self.audit: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.steps = []
        self.audit = []

    def record_audit(self, entry: dict[str, Any]) -> dict[str, Any]:
        cleaned = redact(entry)
        self.audit.append(cleaned)
        return cleaned

    def audit_snapshot(self) -> list[dict[str, Any]]:
        return [dict(entry) for entry in self.audit]

    def record(self, step: dict[str, Any]) -> dict[str, Any]:
        cleaned = redact(step)
        if "token_usage" not in cleaned:
            cleaned["token_usage"] = "missing"
        self.steps.append(cleaned)
        return cleaned

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(step) for step in self.steps]


def get_recorder() -> TraceRecorder:
    recorder = _recorder_var.get()
    if recorder is None:
        recorder = TraceRecorder()
        _recorder_var.set(recorder)
    return recorder


def set_recorder(recorder: TraceRecorder | None) -> None:
    _recorder_var.set(recorder)


def attach_token_usage(traces: list[dict[str, Any]], messages: list[Any]) -> list[dict[str, Any]]:
    """Copy model token usage onto the tool traces that followed each model step."""
    from langchain_core.messages import AIMessage, ToolMessage

    pending: dict[str, int] | str = "missing"
    trace_index = 0
    updated = [dict(step) for step in traces]
    for message in messages:
        if isinstance(message, AIMessage):
            pending = extract_token_usage(message)
        elif isinstance(message, ToolMessage) and trace_index < len(updated):
            updated[trace_index]["token_usage"] = pending
            trace_index += 1
    return updated

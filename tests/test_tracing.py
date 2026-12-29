import os
from unittest.mock import patch

from langchain_core.messages import AIMessage, ToolMessage

from reliability.tracing import attach_token_usage, extract_token_usage, get_recorder, redact
from tools import sql_query


def test_tool_trace_records_name_latency_status_and_retries():
    sql_query.invoke({"query": "SELECT COUNT(*) FROM employees"})
    step = get_recorder().snapshot()[-1]
    assert step["tool_name"] == "sql_query"
    assert step["status"] == "ok"
    assert step["retry_count"] == 0
    assert isinstance(step["latency_ms"], float)
    assert step["token_usage"] == "missing"


def test_missing_usage_is_recorded_as_missing():
    message = AIMessage(content="hello")
    assert extract_token_usage(message) == "missing"


def test_usage_metadata_is_captured_when_present():
    message = AIMessage(
        content="hello",
        usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
    )
    assert extract_token_usage(message) == {
        "input_tokens": 11,
        "output_tokens": 7,
        "total_tokens": 18,
    }


def test_attach_token_usage_copies_model_counts_onto_tool_steps():
    traces = [
        {
            "tool_name": "sql_query",
            "latency_ms": 1.2,
            "status": "ok",
            "retry_count": 0,
            "token_usage": "missing",
        }
    ]
    messages = [
        AIMessage(
            content="",
            tool_calls=[{"name": "sql_query", "args": {"query": "SELECT 1"}, "id": "1"}],
            usage_metadata={"input_tokens": 4, "output_tokens": 2, "total_tokens": 6},
        ),
        ToolMessage(content="1", name="sql_query", tool_call_id="1"),
    ]
    updated = attach_token_usage(traces, messages)
    assert updated[0]["token_usage"]["total_tokens"] == 6


def test_traces_redact_secrets_and_keep_token_usage():
    with patch.dict(os.environ, {"GROQ_API_KEY": "gsk_secret_value"}):
        cleaned = redact(
            {
                "tool_name": "sql_query",
                "token_usage": "missing",
                "api_key": "gsk_secret_value",
                "error": "failed with gsk_secret_value",
            }
        )
    assert cleaned["api_key"] == "[redacted]"
    assert cleaned["token_usage"] == "missing"
    assert "gsk_secret_value" not in cleaned["error"]

from tools import calculator, get_db_schema, sql_query, web_search
from reliability.tracing import get_recorder


def test_sql_query_rejects_non_string():
    result = sql_query.invoke({"query": 12})
    assert result.startswith("Invalid tool input:")
    assert get_recorder().snapshot()[-1]["status"] == "invalid_input"


def test_sql_query_rejects_extra_fields():
    result = sql_query.invoke({"query": "SELECT COUNT(*) FROM employees", "limit": 5})
    assert "Extra inputs are not permitted" in result
    assert get_recorder().snapshot()[-1]["status"] == "invalid_input"


def test_calculator_rejects_empty_expression():
    result = calculator.invoke({"expression": "   "})
    assert result.startswith("Invalid tool input:")


def test_web_search_rejects_missing_query():
    result = web_search.invoke({})
    assert result.startswith("Invalid tool input:")


def test_schema_rejects_non_string_dummy():
    result = get_db_schema.invoke({"dummy": ["employees"]})
    assert result.startswith("Invalid tool input:")


def test_valid_sql_still_runs():
    result = sql_query.invoke({"query": "SELECT COUNT(*) FROM employees"})
    assert result == "200"

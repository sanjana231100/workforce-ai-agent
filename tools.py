import ast

from langchain_core.tools import StructuredTool
from langchain_community.tools import DuckDuckGoSearchRun
import numexpr
from pydantic import ValidationError

from guardrails.isolation import get_tenant_schema, run_tenant_query
from guardrails.tenancy import default_context, tenant_scope
from reliability.circuit_breaker import web_search_breaker
from reliability.executor import TransientToolError, execute_tool, record_validation_failure
from reliability.schemas import (
    CalculatorInput,
    SchemaLookupInput,
    SqlQueryInput,
    WebSearchInput,
)


# ── Tool 1: Web Search ────────────────────────────────────────────────────────

search = DuckDuckGoSearchRun()

WEB_SEARCH_DESCRIPTION = """
Search the web using DuckDuckGo for current information, news,
or anything not available in the local workforce database.
Use this for questions about SAP products, industry trends,
or any real-world facts that need up-to-date information.
"""

SQL_QUERY_DESCRIPTION = """
Run a SQL SELECT query against the workforce SQLite database.
Use this for any questions about employees, salaries, departments,
headcount, contractors, performance ratings, or hire dates.

The database has one table called 'employees' with these columns:
id, name, department, role, employment_type, salary, location,
years_experience, hire_date, performance_rating

employment_type values are: 'full-time' or 'contractor'
performance_rating values are: 'Exceeds Expectations', 'Meets Expectations',
'Below Expectations', 'Outstanding'

Example queries:
- SELECT COUNT(*) FROM employees WHERE department = 'Engineering'
- SELECT AVG(salary) FROM employees WHERE employment_type = 'contractor'
- SELECT name, salary FROM employees WHERE salary > 80000 ORDER BY salary DESC
"""

SCHEMA_DESCRIPTION = """
Returns the workforce database schema showing all table and column names.
Call this first if you are unsure what columns or tables exist
before writing a SQL query.
"""

CALCULATOR_DESCRIPTION = """
Evaluate a mathematical expression and return the result.
Use this for any arithmetic: percentages, averages, ratios, totals.

Examples:
- "14 / 200 * 100"   → percentage calculation
- "95000 * 1.1"      → salary with 10% raise
- "sum([45000, 72000, 98000]) / 3"  → manual average
"""


class GuardedTool(StructuredTool):
    """Keeps the raw arguments of a rejected call for the authz check and audit log."""

    def _parse_input(self, tool_input, tool_call_id):
        try:
            return super()._parse_input(tool_input, tool_call_id)
        except ValidationError as exc:
            exc.raw_args = tool_input if isinstance(tool_input, dict) else {"input": tool_input}
            raise


def _validation_handler(tool_name: str):
    def handle(error) -> str:
        return record_validation_failure(tool_name, error, getattr(error, "raw_args", None))

    return handle


def _run_web_search(query: str) -> str:
    try:
        result = search.run(query)
    except Exception as exc:
        raise TransientToolError(str(exc)) from exc
    if result is None or str(result).strip() == "":
        raise TransientToolError("empty search result")
    return str(result)


def _run_sql_query(query: str) -> str:
    # Block any write operations — agent should only read the database
    forbidden = ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE"]
    if any(word in query.upper() for word in forbidden):
        return "Error: Only SELECT queries are allowed."

    result = run_tenant_query(query)
    lowered = result.lower()
    if result.startswith("SQL Error:") and ("locked" in lowered or "busy" in lowered):
        raise TransientToolError(result)
    return result


def _run_schema(dummy: str = "") -> str:
    return get_tenant_schema()


_SAFE_NODES = (
    ast.Expression, ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.operator, ast.unaryop, ast.boolop, ast.cmpop, ast.Tuple, ast.List, ast.Load, ast.Name,
)


def _check_expression(expression: str) -> None:
    """Allow arithmetic only. Attribute access would let eval reach the host process."""
    for node in ast.walk(ast.parse(expression, mode="eval")):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            continue
        if not isinstance(node, _SAFE_NODES):
            raise ValueError("unsupported expression")


def _run_calculator(expression: str) -> str:
    try:
        result = numexpr.evaluate(expression).item()
        if isinstance(result, float):
            return str(round(result, 2))
        return str(result)
    except Exception:
        try:
            # fallback for expressions numexpr doesn't support
            _check_expression(expression)
            result = eval(expression, {"__builtins__": {}}, {})
            if isinstance(result, float):
                return str(round(result, 2))
            return str(result)
        except Exception as e:
            return f"Calculation error: {str(e)}"


def web_search(query: str) -> str:
    return execute_tool(
        "web_search",
        {"query": query},
        WebSearchInput,
        _run_web_search,
        fallback="Search error: web search is temporarily unavailable.",
        circuit=web_search_breaker,
    )


def _scoped(args: dict, tenant_id: str | None) -> dict:
    return args if tenant_id is None else {**args, "tenant_id": tenant_id}


def sql_query(query: str, tenant_id: str | None = None) -> str:
    return execute_tool(
        "sql_query",
        _scoped({"query": query}, tenant_id),
        SqlQueryInput,
        _run_sql_query,
        fallback="SQL Error: query failed after retries.",
    )


def get_db_schema(dummy: str = "", tenant_id: str | None = None) -> str:
    return execute_tool(
        "get_db_schema",
        _scoped({"dummy": dummy}, tenant_id),
        SchemaLookupInput,
        _run_schema,
        fallback="Error reading schema: lookup failed after retries.",
    )


def calculator(expression: str) -> str:
    return execute_tool(
        "calculator",
        {"expression": expression},
        CalculatorInput,
        _run_calculator,
        fallback="Calculation error: calculator failed.",
        retry=False,
    )


web_search_tool = GuardedTool.from_function(
    func=web_search,
    name="web_search",
    description=WEB_SEARCH_DESCRIPTION,
    args_schema=WebSearchInput,
    handle_validation_error=_validation_handler("web_search"),
)
sql_query_tool = GuardedTool.from_function(
    func=sql_query,
    name="sql_query",
    description=SQL_QUERY_DESCRIPTION,
    args_schema=SqlQueryInput,
    handle_validation_error=_validation_handler("sql_query"),
)
get_db_schema_tool = GuardedTool.from_function(
    func=get_db_schema,
    name="get_db_schema",
    description=SCHEMA_DESCRIPTION,
    args_schema=SchemaLookupInput,
    handle_validation_error=_validation_handler("get_db_schema"),
)
calculator_tool = GuardedTool.from_function(
    func=calculator,
    name="calculator",
    description=CALCULATOR_DESCRIPTION,
    args_schema=CalculatorInput,
    handle_validation_error=_validation_handler("calculator"),
)

# Keep the original exported names as LangChain tools.
web_search = web_search_tool
sql_query = sql_query_tool
get_db_schema = get_db_schema_tool
calculator = calculator_tool

# Tools without web search — used when web search mode is off
db_only_tools = [sql_query, get_db_schema, calculator]

# ── Tools list — imported by agent.py ─────────────────────────────────────────

tools = [web_search, sql_query, get_db_schema, calculator]


# ── Quick test ────────────────────────────────────────────────────────────────

def _self_test():
    print("Testing sql_query tool...")
    print(sql_query.invoke("SELECT COUNT(*) FROM employees"))
    print()

    print("Testing sql_query — contractors in Engineering above $80k...")
    print(sql_query.invoke(
        "SELECT COUNT(*) FROM employees WHERE department='Engineering' "
        "AND employment_type='contractor' AND salary > 80000"
    ))
    print()

    print("Testing calculator tool...")
    print(calculator.invoke("14 / 200 * 100"))
    print()

    print("Testing get_db_schema tool...")
    print(get_db_schema.invoke(""))
    print()

    print("Testing web_search tool...")
    print(web_search.invoke("SAP workforce management software 2024"))


if __name__ == "__main__":
    with tenant_scope(default_context()):
        _self_test()

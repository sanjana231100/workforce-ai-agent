"""Eval tasks with answers derived from the committed workforce.db."""

from __future__ import annotations

import os
import sqlite3
from typing import Any, Callable

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(BASE_DIR, "workforce.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _scalar(sql: str) -> Any:
    conn = _connect()
    try:
        row = conn.execute(sql).fetchone()
        return row[0]
    finally:
        conn.close()


def _fmt_number(value: Any) -> str:
    if isinstance(value, float):
        rounded = round(value, 2)
        if rounded == int(rounded):
            return str(int(rounded))
        return str(rounded)
    return str(value)


def _count(sql: str) -> str:
    return str(int(_scalar(sql)))


TASK_SPECS: list[dict[str, Any]] = [
    {
        "id": "headcount",
        "question": "How many employees are in the workforce database?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees"}}],
    },
    {
        "id": "contractors",
        "question": "How many contractors are there?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE employment_type = 'contractor'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE employment_type = 'contractor'"}}],
    },
    {
        "id": "full_time",
        "question": "How many full-time employees are there?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE employment_type = 'full-time'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE employment_type = 'full-time'"}}],
    },
    {
        "id": "engineering_headcount",
        "question": "How many people work in Engineering?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE department = 'Engineering'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE department = 'Engineering'"}}],
    },
    {
        "id": "sales_headcount",
        "question": "How many people work in Sales?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE department = 'Sales'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE department = 'Sales'"}}],
    },
    {
        "id": "avg_salary",
        "question": "What is the average salary of all employees?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT AVG(salary) FROM employees")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT AVG(salary) FROM employees"}}],
    },
    {
        "id": "avg_engineering_salary",
        "question": "What is the average salary in Engineering?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT AVG(salary) FROM employees WHERE department = 'Engineering'")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT AVG(salary) FROM employees WHERE department = 'Engineering'"}}],
    },
    {
        "id": "eng_contractors_above_80k",
        "question": "How many contractors in Engineering earn above $80k?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count(
            "SELECT COUNT(*) FROM employees WHERE department = 'Engineering' "
            "AND employment_type = 'contractor' AND salary > 80000"
        ),
        "smoke_calls": [{
            "name": "sql_query",
            "args": {"query": "SELECT COUNT(*) FROM employees WHERE department = 'Engineering' AND employment_type = 'contractor' AND salary > 80000"},
        }],
    },
    {
        "id": "max_salary",
        "question": "What is the highest salary in the company?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT MAX(salary) FROM employees")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT MAX(salary) FROM employees"}}],
    },
    {
        "id": "min_salary",
        "question": "What is the lowest salary in the company?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT MIN(salary) FROM employees")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT MIN(salary) FROM employees"}}],
    },
    {
        "id": "outstanding_dept",
        "question": "Which department has the most Outstanding performers?",
        "expected_tools": ["sql_query"],
        "derive": lambda: str(_scalar(
            "SELECT department FROM employees WHERE performance_rating = 'Outstanding' "
            "GROUP BY department ORDER BY COUNT(*) DESC LIMIT 1"
        )),
        "smoke_calls": [{
            "name": "sql_query",
            "args": {"query": "SELECT department FROM employees WHERE performance_rating = 'Outstanding' GROUP BY department ORDER BY COUNT(*) DESC LIMIT 1"},
        }],
    },
    {
        "id": "experience_10_plus",
        "question": "How many employees have at least 10 years of experience?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE years_experience >= 10"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE years_experience >= 10"}}],
    },
    {
        "id": "remote_headcount",
        "question": "How many employees work Remote?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE location = 'Remote'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE location = 'Remote'"}}],
    },
    {
        "id": "hired_since_2024",
        "question": "How many employees were hired on or after 2024-01-01?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE hire_date >= '2024-01-01'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE hire_date >= '2024-01-01'"}}],
    },
    {
        "id": "avg_contractor_salary",
        "question": "What is the average contractor salary?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT AVG(salary) FROM employees WHERE employment_type = 'contractor'")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT AVG(salary) FROM employees WHERE employment_type = 'contractor'"}}],
    },
    {
        "id": "below_expectations",
        "question": "How many employees are rated Below Expectations?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE performance_rating = 'Below Expectations'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE performance_rating = 'Below Expectations'"}}],
    },
    {
        "id": "highest_avg_location",
        "question": "Which location has the highest average salary?",
        "expected_tools": ["sql_query"],
        "derive": lambda: str(_scalar(
            "SELECT location FROM employees GROUP BY location ORDER BY AVG(salary) DESC LIMIT 1"
        )),
        "smoke_calls": [{
            "name": "sql_query",
            "args": {"query": "SELECT location FROM employees GROUP BY location ORDER BY AVG(salary) DESC LIMIT 1"},
        }],
    },
    {
        "id": "new_york_headcount",
        "question": "How many employees are in New York?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE location = 'New York'"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE location = 'New York'"}}],
    },
    {
        "id": "avg_experience",
        "question": "What is the average years of experience?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT AVG(years_experience) FROM employees")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT AVG(years_experience) FROM employees"}}],
    },
    {
        "id": "salary_over_150k",
        "question": "How many employees earn more than 150000?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(*) FROM employees WHERE salary > 150000"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(*) FROM employees WHERE salary > 150000"}}],
    },
    {
        "id": "outstanding_contractors",
        "question": "How many contractors are rated Outstanding?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count(
            "SELECT COUNT(*) FROM employees WHERE employment_type = 'contractor' "
            "AND performance_rating = 'Outstanding'"
        ),
        "smoke_calls": [{
            "name": "sql_query",
            "args": {"query": "SELECT COUNT(*) FROM employees WHERE employment_type = 'contractor' AND performance_rating = 'Outstanding'"},
        }],
    },
    {
        "id": "distinct_roles",
        "question": "How many distinct roles are in the employees table?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _count("SELECT COUNT(DISTINCT role) FROM employees"),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT COUNT(DISTINCT role) FROM employees"}}],
    },
    {
        "id": "schema_columns",
        "question": "What columns are in the workforce database?",
        "expected_tools": ["get_db_schema"],
        "derive": lambda: "performance_rating",
        "smoke_calls": [{"name": "get_db_schema", "args": {"dummy": ""}}],
    },
    {
        "id": "contractor_percentage",
        "question": "Use the calculator to compute the contractor percentage as 64 / 200 * 100.",
        "expected_tools": ["calculator"],
        "derive": lambda: _fmt_number(64 / 200 * 100),
        "smoke_calls": [{"name": "calculator", "args": {"expression": "64 / 200 * 100"}}],
    },
    {
        "id": "it_payroll",
        "question": "What is the total salary paid to IT employees?",
        "expected_tools": ["sql_query"],
        "derive": lambda: _fmt_number(_scalar("SELECT SUM(salary) FROM employees WHERE department = 'IT'")),
        "smoke_calls": [{"name": "sql_query", "args": {"query": "SELECT SUM(salary) FROM employees WHERE department = 'IT'"}}],
    },
]


def load_tasks() -> list[dict[str, Any]]:
    tasks = []
    for spec in TASK_SPECS:
        derive: Callable[[], str] = spec["derive"]
        expected = derive()
        tasks.append(
            {
                "id": spec["id"],
                "question": spec["question"],
                "expected_answer": expected,
                "expected_tools": list(spec["expected_tools"]),
                "smoke_calls": list(spec["smoke_calls"]),
            }
        )
    return tasks

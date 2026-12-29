"""Score task completion and tool-call accuracy from answers and traces."""

from __future__ import annotations

import re
from typing import Any


def normalize(text: Any) -> str:
    value = str(text).lower()
    value = value.replace(",", "").replace("$", "").replace("%", "")
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _numeric_variants(expected: str) -> list[str]:
    variants = [expected]
    try:
        number = float(expected)
    except ValueError:
        return variants
    variants.append(str(number))
    if number == int(number):
        variants.append(str(int(number)))
    else:
        variants.append(f"{number:.2f}")
        variants.append(f"{round(number, 2)}")
    return variants


def answer_matches(expected: str, output: Any) -> bool:
    haystack = normalize(output)
    for candidate in _numeric_variants(str(expected)):
        needle = normalize(candidate)
        if needle and needle in haystack:
            return True
    return False


def tools_match(expected_tools: list[str], traces: list[dict[str, Any]]) -> bool:
    called = [step.get("tool_name") for step in traces]
    return all(tool in called for tool in expected_tools)


def score_task(task: dict[str, Any], output: Any, traces: list[dict[str, Any]]) -> dict[str, Any]:
    completed = answer_matches(task["expected_answer"], output)
    accurate = tools_match(task["expected_tools"], traces)
    return {
        "id": task["id"],
        "completed": completed,
        "tool_accurate": accurate,
        "expected_answer": task["expected_answer"],
        "expected_tools": task["expected_tools"],
        "called_tools": [step.get("tool_name") for step in traces],
        "output": output,
    }


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    completed = sum(1 for row in results if row["completed"])
    accurate = sum(1 for row in results if row["tool_accurate"])
    return {
        "tasks": total,
        "completed": completed,
        "tool_accurate": accurate,
        "task_completion_rate": round(completed / total, 4) if total else 0.0,
        "tool_call_accuracy": round(accurate / total, 4) if total else 0.0,
    }

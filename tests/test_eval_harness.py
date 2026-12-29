from evals.run_eval import run_smoke
from evals.scoring import answer_matches, score_task, summarize, tools_match
from evals.tasks import load_tasks


def test_task_count_is_between_20_and_30():
    tasks = load_tasks()
    assert 20 <= len(tasks) <= 30
    for task in tasks:
        assert task["expected_answer"]
        assert task["expected_tools"]
        assert task["question"]


def test_expected_answers_come_from_the_database():
    tasks = {task["id"]: task for task in load_tasks()}
    assert tasks["headcount"]["expected_answer"] == "200"
    assert tasks["contractors"]["expected_answer"] == "64"
    assert tasks["full_time"]["expected_answer"] == "136"
    assert tasks["eng_contractors_above_80k"]["expected_answer"] == "12"


def test_scoring_counts_completion_and_tool_accuracy():
    task = {
        "id": "demo",
        "expected_answer": "64",
        "expected_tools": ["sql_query"],
    }
    hit = score_task(task, "There are 64 contractors.", [{"tool_name": "sql_query"}])
    miss = score_task(task, "I am not sure.", [{"tool_name": "calculator"}])
    assert hit["completed"] is True
    assert hit["tool_accurate"] is True
    assert miss["completed"] is False
    assert miss["tool_accurate"] is False
    summary = summarize([hit, miss])
    assert summary["task_completion_rate"] == 0.5
    assert summary["tool_call_accuracy"] == 0.5


def test_answer_and_tool_helpers():
    assert answer_matches("106872.5", "Average salary is 106,872.50")
    assert tools_match(["sql_query", "calculator"], [{"tool_name": "sql_query"}, {"tool_name": "calculator"}])
    assert not tools_match(["sql_query"], [{"tool_name": "calculator"}])


def test_smoke_mode_runs_harness_without_network():
    report = run_smoke()
    assert report["mode"] == "smoke"
    assert "not the agent's accuracy" in report["note"]
    assert report["tasks"] == len(load_tasks())
    assert report["task_completion_rate"] == 1.0
    assert report["tool_call_accuracy"] == 1.0

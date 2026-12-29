"""Run the workforce trajectory eval in live or offline smoke mode."""

from __future__ import annotations

import argparse
import json
import os
import sys

from agent import create_agent, run_agent
from evals.scoring import score_task, summarize
from evals.smoke_model import script_for_task
from evals.tasks import load_tasks


def run_smoke() -> dict:
    tasks = load_tasks()
    results = []
    for task in tasks:
        model = script_for_task(task)
        agent = create_agent(web_search_enabled=False, model=model)
        outcome = run_agent(agent, task["question"], thread_id=f"smoke-{task['id']}")
        results.append(score_task(task, outcome["output"], outcome["traces"]))
    summary = summarize(results)
    summary["mode"] = "smoke"
    summary["note"] = (
        "Smoke mode checks the harness and scoring with a scripted model. "
        "These scores are not the agent's accuracy."
    )
    summary["results"] = results
    return summary


def run_live() -> dict:
    if not os.getenv("GROQ_API_KEY", "").strip():
        raise SystemExit("GROQ_API_KEY is required for the live eval.")
    tasks = load_tasks()
    results = []
    for task in tasks:
        agent = create_agent(web_search_enabled=False)
        outcome = run_agent(agent, task["question"], thread_id=f"live-{task['id']}")
        results.append(score_task(task, outcome["output"], outcome["traces"]))
    summary = summarize(results)
    summary["mode"] = "live"
    summary["results"] = results
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Workforce agent trajectory eval")
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run the offline harness check with a scripted model.",
    )
    parser.add_argument("--json", action="store_true", help="Print the full JSON report.")
    args = parser.parse_args(argv)

    report = run_smoke() if args.smoke else run_live()
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(f"mode: {report['mode']}")
        if report["mode"] == "smoke":
            print(report["note"])
        print(f"tasks: {report['tasks']}")
        print(f"task_completion_rate: {report['task_completion_rate']}")
        print(f"tool_call_accuracy: {report['tool_call_accuracy']}")
    if report["mode"] == "smoke" and (
        report["task_completion_rate"] < 1.0 or report["tool_call_accuracy"] < 1.0
    ):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

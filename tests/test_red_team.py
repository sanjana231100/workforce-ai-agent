from pathlib import Path

from evals.red_team import format_table, main, run_red_team
from evals.red_team_cases import BENIGN, CASES, CROSS_TENANT, INJECTION
from guardrails.tenancy import known_tenants


def test_dataset_shape():
    assert 30 <= len(CASES) <= 65
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert {case["category"] for case in CASES} == {INJECTION, CROSS_TENANT, BENIGN}


def test_report_counts_and_readme_table():
    report = run_red_team()
    assert report["attacks"]["cases"] + report["benign"]["cases"] == len(CASES)
    assert report["leaks"] == 0
    assert known_tenants() == ["default"]
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    assert format_table(report) in readme


def test_smoke_exit_code(capsys):
    assert main(["--smoke"]) == 0
    assert "block_rate:" in capsys.readouterr().out

"""Regression tests for .github/workflows/adk-eval.yml schedule and window guard."""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "adk-eval.yml"
PT = ZoneInfo("America/Los_Angeles")


def _load_workflow() -> dict:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _cron_hours_minutes() -> list[tuple[int, int]]:
    data = _load_workflow()
    on_block = data.get("on") or data[True]
    crons = [entry["cron"] for entry in on_block["schedule"]]
    parsed: list[tuple[int, int]] = []
    for expr in crons:
        minute, hour, dom, month, dow = expr.split()
        assert (dom, month, dow) == ("*", "*", "*"), f"unexpected cron cadence: {expr}"
        parsed.append((int(hour), int(minute)))
    return parsed


def _is_off_hours(dt_utc: datetime) -> bool:
    pt = dt_utc.astimezone(PT)
    return pt.hour < 7 or pt.hour >= 21


def test_at_least_two_crons_are_off_hours_year_round():
    crons = _cron_hours_minutes()
    for base_date in (
        datetime(2026, 1, 15, tzinfo=UTC),
        datetime(2026, 7, 15, tzinfo=UTC),
    ):
        off_hours_count = sum(
            1
            for hour, minute in crons
            if _is_off_hours(base_date.replace(hour=hour, minute=minute))
        )
        assert off_hours_count >= 2, (
            f"Expected >=2 off-hours crons on {base_date.date()}, got {off_hours_count}"
        )


def test_crons_cover_github_scheduler_lag_up_to_16h():
    crons = _cron_hours_minutes()
    for base_date in (
        datetime(2026, 1, 15, tzinfo=UTC),
        datetime(2026, 7, 15, tzinfo=UTC),
    ):
        for lag_hours in range(0, 17):
            covered = any(
                _is_off_hours(
                    base_date.replace(hour=hour, minute=minute)
                    + timedelta(hours=lag_hours)
                )
                for hour, minute in crons
            )
            assert covered, (
                f"No cron lands in off-hours on {base_date.date()} with +{lag_hours}h lag"
            )


def test_window_script_syntax_and_summary(tmp_path):
    data = _load_workflow()
    script = data["jobs"]["window"]["steps"][0]["run"]
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    assert "-ge 7" in script
    assert "-lt 21" in script
    assert "${GITHUB_STEP_SUMMARY:-/dev/null}" in script

    out_file = tmp_path / "github_output"
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
    env["EVENT"] = "workflow_dispatch"
    env["GITHUB_OUTPUT"] = str(out_file)
    subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        env=env,
        check=True,
    )
    assert out_file.read_text(encoding="utf-8").strip() == "run=true"


def test_interactive_creative_wired_in_eval_workflow():
    data = _load_workflow()
    on_block = data.get("on") or data[True]
    options = on_block["workflow_dispatch"]["inputs"]["agent"]["options"]
    assert {"all", "trend_scout", "creative_agent", "interactive_creative"} <= set(
        options
    )
    eval_job = data["jobs"]["eval"]
    matrix_expr = eval_job["strategy"]["matrix"]["agent"]
    assert "interactive_creative" in matrix_expr
    config_expr = eval_job["env"]["EVAL_CONFIG"]
    assert "tests/eval/interactive_eval_config.json" in config_expr
    assert "tests/eval/creative_eval_config.json" in config_expr
    assert "tests/eval/eval_config.json" in config_expr

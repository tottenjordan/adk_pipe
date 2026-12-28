"""Regression tests for `.github/ci-paths.json`, `scripts/ci_path_filter.py`, and `ci-gate.yml`."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from scripts.ci_path_filter import evaluate_suites, matches_paths

REPO_ROOT = Path(__file__).resolve().parents[1]
CI_PATHS_FILE = REPO_ROOT / ".github" / "ci-paths.json"
CI_GATE_PATH = REPO_ROOT / ".github" / "workflows" / "ci-gate.yml"
LOCK_SYNC_PATH = REPO_ROOT / ".github" / "workflows" / "dependabot-lock-sync.yml"
CALLED_WORKFLOWS = (
    "python-ci.yml",
    "frontend-tests.yml",
    "crf-deps.yml",
    "markdown-lint.yml",
)

REQUIRED_PYTHON_CI_PATHS = [
    "tests/fixtures/person_slugs.json",
    "tests/fixtures/timely_expiry.json",
    "tests/fixtures/render_parity.json",
    "tests/fixtures/judge_prompts_golden.json",
    "tests/fixtures/trend_scout_tool_declarations.json",
    "tests/fixtures/bandit_parity/clear_winner.json",
    "tests/eval/eval_config.json",
    "tests/eval/creative_eval_config.json",
    "tests/eval/interactive_eval_config.json",
    "tests/eval/evalsets/creative_agent_evalset.json",
    "tests/eval/evalsets/interactive_creative_evalset.json",
    "docs/baselines/eval_efficiency.json",
    "docs/baselines/main.md",
    "deployment/bq_schemas/person_references.json",
    "deployment/create_bq_tables.sh",
    "deployment/backend_entrypoint.sh",
    "deployment/cloudbuild.agents.yaml",
    "deployment/deploy.env",
    "deployment/cleanup/apply.sh",
    "deployment/cleanup/ar-cpr.json",
    "deployment/bandit/cloudbuild.bandit.yaml",
    "bandit_stack/bandit/scenarios/clear_winner.yaml",
    "bandit_stack/bandit_serving/Dockerfile",
    "bandit_stack/bandit_serving/requirements.txt",
    "Dockerfile",
    ".dockerignore",
    ".env.example",
    ".gitignore",
    "CLAUDE.md",
    "cloudbuild.yaml",
    "cloud_functions/creative_fanout/Dockerfile",
    "cloud_functions/creative_fanout/Dockerfile.dockerignore",
    "cloud_functions/creative_fanout/requirements.lock.txt",
    "docs/bandit/contracts.md",
    "docs/reference/configuration.md",
    "experiments/temperature_ab/arms.example.json",
    "frontend/.dockerignore",
    "frontend/src/__tests__/fixtures/scenario-preview-golden.json",
    "frontend/src/__tests__/fixtures/scenario-shifts-golden.json",
    "frontend/src/lib/scenario-presets.generated.json",
    "scripts/ci_path_filter.py",
    ".github/ci-paths.json",
    ".github/dependabot.yml",
    ".github/workflows/adk-eval.yml",
    ".github/workflows/ci-gate.yml",
    ".github/workflows/dependabot-lock-sync.yml",
    ".github/workflows/python-ci.yml",
]

EXCLUDED_PATHS = [
    "README.md",
    "deployment/README.md",
    "frontend/src/app/page.tsx",
    "docs/plans/README.md",
]


def _load_ci_paths() -> dict[str, list[str]]:
    return json.loads(CI_PATHS_FILE.read_text(encoding="utf-8"))


def test_glob_matcher_handles_double_star_and_negation():
    patterns = [
        "**.py",
        "/Dockerfile",
        "a/**/b",
        "**/foo.txt",
        "deployment/**",
        "!/deployment/README.md",
    ]
    assert matches_paths("a/b/c.py", patterns) is True
    assert matches_paths("Dockerfile", patterns) is True
    assert matches_paths("a/b", patterns) is True
    assert matches_paths("a/x/y/b", patterns) is True
    assert matches_paths("foo.txt", patterns) is True
    assert matches_paths("dir/foo.txt", patterns) is True
    assert matches_paths("deployment/deploy.env", patterns) is True
    assert matches_paths("deployment/README.md", patterns) is False
    assert matches_paths("README.md", patterns) is False


def test_python_ci_paths_cover_all_tested_non_py_files():
    paths = _load_ci_paths()["python_ci"]
    missing = []
    for rel in REQUIRED_PYTHON_CI_PATHS:
        assert (REPO_ROOT / rel).exists(), f"Tracked fixture missing on disk: {rel}"
        if not matches_paths(rel, paths):
            missing.append(rel)
    assert not missing, f"Python CI paths filter skips tested files: {missing}"


def test_python_ci_paths_skip_unrelated_docs_and_frontend():
    paths = _load_ci_paths()["python_ci"]
    unexpected = []
    for rel in EXCLUDED_PATHS:
        assert (REPO_ROOT / rel).exists(), f"Expected file missing on disk: {rel}"
        if matches_paths(rel, paths):
            unexpected.append(rel)
    assert not unexpected, f"Python CI paths unexpectedly match: {unexpected}"


def test_evaluate_suites_handles_all_true_and_selective_diffs():
    config = _load_ci_paths()
    assert evaluate_suites(config, None) == {
        "python_ci": True,
        "frontend_tests": True,
        "crf_deps": True,
        "markdown_lint": True,
    }
    assert evaluate_suites(config, ["README.md"]) == {
        "python_ci": False,
        "frontend_tests": False,
        "crf_deps": False,
        "markdown_lint": True,
    }
    assert evaluate_suites(config, ["frontend/src/app/page.tsx"]) == {
        "python_ci": False,
        "frontend_tests": True,
        "crf_deps": False,
        "markdown_lint": False,
    }


def test_ci_gate_and_reusable_workflows_are_wired():
    gate = yaml.safe_load(CI_GATE_PATH.read_text(encoding="utf-8"))
    on_block = gate.get("on") or gate[True]
    assert {"pull_request", "workflow_dispatch"} <= set(on_block)
    jobs = gate["jobs"]
    assert jobs["ci-gate"]["name"] == "CI Gate"
    called = {jobs[j].get("uses") for j in jobs if "uses" in jobs[j]}
    assert called == {f"./.github/workflows/{wf}" for wf in CALLED_WORKFLOWS}

    for wf in CALLED_WORKFLOWS:
        data = yaml.safe_load(
            (REPO_ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
        )
        wf_on = data.get("on") or data[True]
        assert {"workflow_call", "workflow_dispatch"} <= set(wf_on), wf
        assert "pull_request" not in wf_on, wf
        assert "concurrency" not in data, wf

    lock_sync = LOCK_SYNC_PATH.read_text(encoding="utf-8")
    assert "gh workflow run ci-gate.yml --ref" in lock_sync

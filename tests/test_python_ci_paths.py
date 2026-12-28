"""Regression tests for .github/workflows/python-ci.yml pull_request paths."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
PYTHON_CI_PATH = REPO_ROOT / ".github" / "workflows" / "python-ci.yml"

REQUIRED_PYTHON_CI_PATHS = [
    "tests/fixtures/person_slugs.json",
    "tests/fixtures/timely_expiry.json",
    "tests/fixtures/render_parity.json",
    "tests/fixtures/judge_prompts_golden.json",
    "tests/fixtures/trend_scout_tool_declarations.json",
    "tests/fixtures/bandit_parity/clear_winner.json",
    "tests/eval/eval_config.json",
    "tests/eval/creative_eval_config.json",
    "tests/eval/evalsets/creative_agent_evalset.json",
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
    ".github/dependabot.yml",
    ".github/workflows/adk-eval.yml",
    ".github/workflows/python-ci.yml",
]

EXCLUDED_PATHS = [
    "README.md",
    "deployment/README.md",
    "frontend/src/app/page.tsx",
    "docs/plans/README.md",
]


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    parts: list[str] = ["^"]
    i = 0
    n = len(pattern)
    while i < n:
        if pattern[i : i + 3] == "**/":
            parts.append("(?:.+/)?")
            i += 3
        elif pattern[i : i + 2] == "**":
            parts.append(".*")
            i += 2
        elif pattern[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(pattern[i]))
            i += 1
    parts.append("$")
    return re.compile("".join(parts))


def _matches_paths(rel_path: str, patterns: list[str]) -> bool:
    matched = False
    for raw in patterns:
        negated = raw.startswith("!")
        pat = (raw[1:] if negated else raw).lstrip("/")
        if _glob_to_regex(pat).match(rel_path):
            matched = not negated
    return matched


def _load_python_ci_paths() -> list[str]:
    data = yaml.safe_load(PYTHON_CI_PATH.read_text(encoding="utf-8"))
    on_block = data.get("on") or data[True]
    return list(on_block["pull_request"]["paths"])


def test_glob_matcher_handles_double_star_and_negation():
    patterns = [
        "**.py",
        "/Dockerfile",
        "a/**/b",
        "**/foo.txt",
        "deployment/**",
        "!/deployment/README.md",
    ]
    assert _matches_paths("a/b/c.py", patterns) is True
    assert _matches_paths("Dockerfile", patterns) is True
    assert _matches_paths("a/b", patterns) is True
    assert _matches_paths("a/x/y/b", patterns) is True
    assert _matches_paths("foo.txt", patterns) is True
    assert _matches_paths("dir/foo.txt", patterns) is True
    assert _matches_paths("deployment/deploy.env", patterns) is True
    assert _matches_paths("deployment/README.md", patterns) is False
    assert _matches_paths("README.md", patterns) is False


def test_python_ci_paths_cover_all_tested_non_py_files():
    paths = _load_python_ci_paths()
    missing = []
    for rel in REQUIRED_PYTHON_CI_PATHS:
        assert (REPO_ROOT / rel).exists(), f"Tracked fixture missing on disk: {rel}"
        if not _matches_paths(rel, paths):
            missing.append(rel)
    assert not missing, f"Python CI paths filter skips tested files: {missing}"


def test_python_ci_paths_skip_unrelated_docs_and_frontend():
    paths = _load_python_ci_paths()
    unexpected = []
    for rel in EXCLUDED_PATHS:
        assert (REPO_ROOT / rel).exists(), f"Expected file missing on disk: {rel}"
        if _matches_paths(rel, paths):
            unexpected.append(rel)
    assert not unexpected, f"Python CI paths unexpectedly match: {unexpected}"

# CI and Eval Workflow Hygiene Implementation Plan

**Goal:** Open a single clean PR against `main` with atomic commits that fix the PST cron self-skip and lag blackout gap in `.github/workflows/adk-eval.yml`, refresh `creative_agent`'s stale efficiency baseline in `docs/baselines/eval_efficiency.json` and `docs/baselines/main.md`, widen `.github/dependabot.yml`'s `fastapi` ignore to `>=0.149.0`, and close `.github/workflows/python-ci.yml`'s non-`.py` path-filter gaps.

**Architecture:** All four workstreams touch disjoint source/config/test files, executed in one isolated git worktree (`ci/eval-and-workflow-hygiene` off `origin/main`) with parallel Red/Green batches, automated mutation checks, a consolidated CI gate (`ruff`, `ty`, `pytest`, `markdownlint-cli2`), and a five-axis code quality review before opening the PR.

**Tech Stack:** Git worktrees, GitHub Actions YAML, Dependabot v2 YAML, Python 3.13, `uvx uv==0.12.19`, `pytest`, `ruff`, `ty`, `PyYAML`, `packaging`, `markdownlint-cli2`, `gh` CLI.

---

## Tasks

### Task 1: Fix PST Cron Self-Skip and Lag Coverage in `adk-eval.yml`

**Files:**

- Modify: `.github/workflows/adk-eval.yml`
- Modify: `deployment/README.md`
- Modify: `docs/reference/testing.md`
- Create: `tests/test_adk_eval_workflow.py`

1. Write failing tests verifying >=2 scheduled crons land in off-hours (`<07:00` or `>=21:00 America/Los_Angeles`) in both PST and PDT, covering 0–16 hours of scheduler lag, plus `bash -n` and `GITHUB_STEP_SUMMARY` logging in `window`.
2. Replace `17 4 * * *` with `17 5 * * *` (`21:17 PST` / `22:17 PDT`) and add `17 21 * * *` (lag-catchup slot for 8–16 h GitHub cron delay), logging skip/run decisions to `$GITHUB_STEP_SUMMARY`.
3. Update `deployment/README.md` and `docs/reference/testing.md`.

### Task 2: Refresh `creative_agent` Efficiency Baseline

**Files:**

- Modify: `docs/baselines/eval_efficiency.json`
- Modify: `docs/baselines/main.md`
- Modify: `tests/test_eval_efficiency_gate.py`

1. Add regression tests asserting `eval_efficiency.json` covers every evalset case/metric, stays synchronized with `docs/baselines/main.md`, reflects `tool_call_count_v1 == 6.0` for `creative_agent`, and passes the 2026-12-28 observed run (`273,170` / `246,105` tokens).
2. Update `creative_agent` in `docs/baselines/eval_efficiency.json` to the 15-run clean median (2026-12-05..28) and sync `docs/baselines/main.md` (both `trend_scout` and `creative_agent` rows + provenance note).

### Task 3: Widen `fastapi` Ignore in `.github/dependabot.yml`

**Files:**

- Modify: `.github/dependabot.yml`
- Create: `tests/test_dependabot_config.py`

1. Write failing test checking `.github/dependabot.yml`'s `uv` ignore rule for `fastapi` blocks `0.149.0` and `0.150.0` while `google-adk` is held `<2.11.0`, without blocking `0.141.1` or `0.148.0`.
2. Change `fastapi` ignore from `versions: [">=0.150.0"]` to `versions: [">=0.149.0"]`.

### Task 4: Close `python-ci.yml` Non-`.py` Path-Filter Gaps

**Files:**

- Modify: `.github/workflows/python-ci.yml`
- Modify: `docs/reference/testing.md`
- Create: `tests/test_python_ci_paths.py`

1. Write failing test implementing GitHub Actions sequential `paths:` matching across all 34 verified non-`.py` files read by `pytest` (and verifying unrelated docs/frontend files stay excluded).
2. Add missing paths (`Dockerfile`, `.dockerignore`, `.env.example`, `cloudbuild.yaml`, `bandit_stack/**`, `cloud_functions/creative_fanout/Dockerfile`, `cloud_functions/creative_fanout/requirements*.txt`, `deployment/**`, `!deployment/README.md`, `docs/baselines/eval_efficiency.json`, `docs/baselines/main.md`, `experiments/temperature_ab/arms.example.json`, `frontend/src/__tests__/fixtures/scenario-*-golden.json`, `tests/eval/**`, `tests/fixtures/**`, `.github/dependabot.yml`, `.github/workflows/adk-eval.yml`).
3. Update `docs/reference/testing.md`.

### Task 5: Full CI Verification, Mutation Checks, Review, and PR

1. Run targeted tests, one mutation check per track, `ruff format --check .`, `ruff check .`, `ty check`, `pytest tests/ -q -n 16`, and `npx --yes markdownlint-cli2 "**/*.md"`.
2. Run a five-axis `code-review-and-quality` review on the committed diff.
3. Push `ci/eval-and-workflow-hygiene` and open a PR against `main`.

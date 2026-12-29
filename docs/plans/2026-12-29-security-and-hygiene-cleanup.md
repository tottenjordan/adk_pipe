# Security & Hygiene Cleanup Implementation Plan

**Goal:** Resolve all actionable remaining Dependabot alerts (CRF hashed lockfile, frontend PRs `#560`–`#562` + `minimatch`, and `google-cloud-aiplatform` / `litellm`), clean up superseded October Agent Engines (`v56`/`v52`/`v28`), sync `bandit_serving/requirements.txt`, scope ADK 2.17.1's upstream `AgentTool` deprecation warning filter in `pyproject.toml`, and roll out the affected production services (`trend-trawler-api`, `creative-trawler-crf`, `creative-worker-crf`, and Agent Engines `v59`/`v55`/`v31`).

**Architecture:** Four waves maximize parallelism: (1) merge green frontend PRs `#560`–`#562` while deleting superseded engines `v56`/`v52`/`v28`; (2) execute four disjoint PRs in parallel scratch worktrees (`fix/crf-lock-security`, `fix/frontend-minimatch-security`, `chore/upgrade-aiplatform-litellm`, `chore/pytest-adk-agenttool-warning-filter`) with concurrent GitHub `CI Gate` runs and a five-axis `code-review-and-quality` review; (3) squash-merge all four green PRs cleanly and verify local `main` via Airlock + PyPI checks; (4) run cached `cloudbuild.yaml` and `deployment/cloudbuild.agents.yaml` (`_SMOKE=true`) concurrently, then update Cloud Run and Agent Engine handoff.

**Tech Stack:** Git worktrees, `gh` CLI, `uvx uv==0.12.19` (`UV_NO_CONFIG=1` for PyPI locks, Airlock for local sync), `npm`, `pytest`, `ruff`, `ty`, `markdownlint-cli2`, `gcloud`, `bq`.

---

## Tasks

### Task 1 (Wave 1): Merge Frontend Security PRs `#560`–`#562` & Delete Superseded Engines (`v56`, `v52`, `v28`)

1. Squash-merge green frontend Dependabot PRs `#560` (`cross-spawn`), `#561` (`postcss-selector-parser`), and `#562` (`vite`). Leave `#552` (`fastapi` `0.168.5`, not yet in Airlock) open.
2. Delete only superseded October Agent Engines (`1029921612708708352`, `7086137211615182848`, `2910966105507889152`), keeping `v57`/`v53`/`v29` as rollback anchors.

### Task 2 (Wave 2, PR 1 — `fix/crf-lock-security`): Recompile CRF Hashed Lockfile

**Files:**

- Modify: `cloud_functions/creative_fanout/requirements.lock.txt`

1. Recompile `requirements.lock.txt` from pure PyPI with `--upgrade-package certifi --upgrade-package pyasn1 --upgrade-package opentelemetry-api`, then re-run plain `uv pip compile requirements.txt --universal --generate-hashes --python-version 3.13 -o requirements.lock.txt -q` so the lockfile header and drift check match `.github/workflows/crf-deps.yml`.
2. Verify zero Airlock URLs, run an isolated `--require-hashes` install + `pytest tests/test_crf_*.py -q`, open PR.

### Task 3 (Wave 2, PR 2 — `fix/frontend-minimatch-security`): Resolve `minimatch` Advisories in Frontend Lockfile

**Files:**

- Modify: `frontend/package-lock.json`

1. Run `npm --prefix frontend update --package-lock-only --registry=https://registry.npmjs.org typescript-eslint` so `@typescript-eslint/typescript-estree` (`8.75.0`) pulls `minimatch >= 11.0.8` instead of vulnerable `10.2.4`.
2. Verify zero Airlock URLs, run `npm ci`, `npm run lint`, `npm test`, and `npm run build`, open PR.

### Task 4 (Wave 2, PR 3 — `chore/upgrade-aiplatform-litellm`): Upgrade `google-cloud-aiplatform` (`2.13.0`), `litellm`, and Bandit Pins

**Files:**

- Modify: `pyproject.toml`, `uv.lock`, `requirements.txt`, `bandit_stack/bandit_serving/requirements.txt`, `tests/test_build_image.py`

1. Bump `google-cloud-aiplatform` floor to `>=2.13.0,<3.0.0`, re-lock with Airlock-available `litellm==1.108.33`, `boto3==1.45.6`, and `botocore==1.45.6`, re-export `requirements.txt`, and sync `bandit_stack/bandit_serving/requirements.txt` (`google-cloud-storage==3.18.2`, `google-cloud-aiplatform[prediction]==2.13.0`, `google-cloud-bigquery==3.47.2`) + `tests/test_build_image.py`.
2. Verify `uv lock --check` (PyPI), Airlock `uv sync --frozen`, `ruff`, `ty`, and full `pytest tests/ -n 4`, open PR.

### Task 5 (Wave 2, PR 4 — `chore/pytest-adk-agenttool-warning-filter`): Scope ADK 2.17 `AgentTool` Warning Filter

**Files:**

- Modify: `pyproject.toml`
- Create: `docs/plans/2026-12-29-security-and-hygiene-cleanup.md`

1. Add a module-scoped `filterwarnings` entry in `pyproject.toml` targeting `google.adk.runners` for ADK 2.17.1's `AgentTool.run_async(..., plugins=...)` deprecation warning, verify `0 warnings` and mutation check confirming first-party warnings still surface, lint Markdown, open PR.

### Task 6 (Waves 3–4): Merge Green PRs, Verify Local `main`, and Deploy Updated Services

1. Complete five-axis `code-review-and-quality` review + green `CI Gate` on all 4 PRs, squash-merge, pull `main`, sync via Airlock, verify full suite (`0 warnings`) and Dependabot alerts.
2. Submit `cloudbuild.yaml` (`_DEPLOY=false`) and `deployment/cloudbuild.agents.yaml` (`v59`/`v55`/`v31`, `_SMOKE=true`) concurrently, deploy `trend-trawler-api` + `creative-trawler-crf` + `creative-worker-crf`, and run `deployment/engine_handoff.py apply --update-worker`.

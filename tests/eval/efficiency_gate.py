"""Efficiency regression gate over ``adk eval``'s informational metrics.

``adk eval`` always reports four reference-free efficiency metrics per eval case
(status INFORMATIONAL, per-invocation averages): ``token_usage_v1``,
``inference_call_count_v1``, ``tool_call_count_v1`` and ``invocation_duration_v1``
(seconds). They cannot be given thresholds in the eval config (ADK raises), and
``adk eval`` exits 0 even when cases FAIL — so this script is the CI signal.

It reads the newest ``agents/<agent>/.adk/eval_history/*.evalset_result.json`` and,
per eval case:

* FAILS if the case did not pass (baseline or not). A case passes when the
  deterministic tool-use check over its trace passes (``TOOL_SPECS``: the
  root agent's function calls must be allowed tools, required ones called,
  e.g. creative_agent's ``creative_pipeline`` exactly once and last; sub-agent
  calls are ignored) AND every other non-informational metric PASSED. The LLM
  ``rubric_based_tool_use_quality_v1`` is advisory for agents with a spec
  (reported, with a warning when it disagrees): its judge intermittently
  counts sub-agent calls as extra root calls. Agents without a spec skip the
  deterministic check and keep the rubric gating;
* FAILS if a gated metric exceeds its baseline by more than ``TOLERANCES``;
* WARNS if ``invocation_duration_v1`` exceeds its baseline by more than
  ``WARN_ONLY`` (latency is too noisy under the shared quota to gate on);
* notes (warning, not failure) a missing or zero baseline.

Baselines live in ``docs/baselines/eval_efficiency.json`` as
``{agent: {eval_id: {metric: value}}}``; refresh with ``--update-baseline``
(refuses when any case failed) and land the diff in a reviewed PR.

Usable both as ``python tests/eval/efficiency_gate.py`` and as the module
``tests.eval.efficiency_gate`` (it imports nothing from the repo).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.adk.evaluation.eval_case import InvocationEvents
from google.adk.evaluation.eval_metrics import EvalStatus
from google.adk.evaluation.eval_result import EvalCaseResult, EvalSetResult

TOLERANCES: dict[str, float] = {
    "token_usage_v1": 0.25,
    "inference_call_count_v1": 0.30,
    "tool_call_count_v1": 0.30,
}
WARN_ONLY: dict[str, float] = {"invocation_duration_v1": 0.50}
METRICS: tuple[str, ...] = (*TOLERANCES, *WARN_ONLY)

HISTORY_GLOB = "*.evalset_result.json"

# The LLM tool-use rubric is advisory for agents with a ToolSpec: its judge
# intermittently misreads sub-agent calls (generate_image inside
# creative_pipeline) as extra root calls and scores a correct trace 0.0. The
# deterministic check below gates instead.
TOOL_USE_METRIC = "rubric_based_tool_use_quality_v1"
TOOL_CHECK_ROW = "tool_use_check"


@dataclass(frozen=True)
class ToolSpec:
    """Expected root-agent tool calls for one agent (sub-agent calls ignored)."""

    root_author: str
    allowed: frozenset[str]
    required: frozenset[str] = frozenset()
    exactly_once: frozenset[str] = frozenset()
    last: str | None = None
    forbidden: frozenset[str] = frozenset()


TOOL_SPECS: dict[str, ToolSpec] = {
    # tests/eval/creative_eval_config.json: memorize missing fields, then
    # creative_pipeline exactly once, as the last root call.
    "creative_agent": ToolSpec(
        root_author="root_agent",
        allowed=frozenset({"memorize", "creative_pipeline"}),
        required=frozenset({"creative_pipeline"}),
        exactly_once=frozenset({"creative_pipeline"}),
        last="creative_pipeline",
    ),
    # tests/eval/interactive_eval_config.json: turn 1 stores missing fields,
    # runs combined_research_pipeline once, and pauses at checkpoint 1
    # (review_research) without advancing into later stages.
    "interactive_creative": ToolSpec(
        root_author="root_agent",
        allowed=frozenset(
            {
                "combined_research_pipeline",
                "ad_creative_pipeline",
                "visual_generation_pipeline",
                "visual_concept_reviser",
                "prepare_copy_revision",
                "ad_copy_user_reviser",
                "visual_generator_resilient",
                "video_storyboard_pipeline",
                "video_render_pipeline",
                "finalize_pipeline",
                "review_research",
                "review_ad_copies",
                "review_visual_concepts",
                "review_video_storyboard",
                "save_draft_report_artifact",
                "memorize",
            }
        ),
        required=frozenset({"combined_research_pipeline", "review_research"}),
        exactly_once=frozenset({"combined_research_pipeline", "review_research"}),
        last="review_research",
        forbidden=frozenset(
            {
                "ad_creative_pipeline",
                "visual_generation_pipeline",
                "visual_concept_reviser",
                "prepare_copy_revision",
                "ad_copy_user_reviser",
                "visual_generator_resilient",
                "video_storyboard_pipeline",
                "video_render_pipeline",
                "finalize_pipeline",
                "review_ad_copies",
                "review_visual_concepts",
                "review_video_storyboard",
                "save_draft_report_artifact",
            }
        ),
    ),
    # trend_scout/agent.py root tools; required = the eval_config.json
    # "all_tools_used" rubric (also the evalset's expected trajectory).
    "trend_scout": ToolSpec(
        root_author="trend_scout",
        allowed=frozenset(
            {
                "gather_trends_agent",
                "trend_digest",
                "understand_trends_agent_resilient",
                "pick_trends_agent",
                "review_trends",
                "save_search_trends_to_session_state",
                "save_session_state_to_gcs",
                "record_research_gaps",
                "write_trends_to_bq",
                "write_to_file",
                "memorize",
            }
        ),
        required=frozenset(
            {
                "memorize",
                "gather_trends_agent",
                "understand_trends_agent_resilient",
                "pick_trends_agent",
                "save_search_trends_to_session_state",
                "write_trends_to_bq",
                "write_to_file",
                "save_session_state_to_gcs",
            }
        ),
    ),
}


def root_tool_calls(case: EvalCaseResult, root_author: str) -> list[str] | None:
    """Function-call names authored by the root agent, in order.

    ``None`` when the case carries no invocation-event trace at all.
    """
    calls: list[str] = []
    traced = False
    for per_inv in case.eval_metric_result_per_invocation:
        data = per_inv.actual_invocation.intermediate_data
        if not isinstance(data, InvocationEvents):
            continue
        for event in data.invocation_events:
            traced = True
            if event.author != root_author or event.content is None:
                continue
            for part in event.content.parts or []:
                if part.function_call is not None:
                    calls.append(part.function_call.name or "")
    return calls if traced else None


def check_tool_use(calls: list[str] | None, spec: ToolSpec) -> list[str]:
    """Problems with the root agent's tool calls (empty list = check passed)."""
    if calls is None:
        return ["no invocation-event trace to check root tool calls"]
    problems: list[str] = []
    extra = sorted({c for c in calls if c not in spec.allowed})
    if extra:
        problems.append(f"unexpected root tool call(s): {', '.join(extra)}")
    forbidden_called = sorted(set(calls) & spec.forbidden)
    if forbidden_called:
        problems.append(f"forbidden root tool call(s): {', '.join(forbidden_called)}")
    missing = sorted(spec.required - set(calls))
    if missing:
        problems.append(f"required root tool(s) not called: {', '.join(missing)}")
    for name in sorted(spec.exactly_once):
        n = calls.count(name)
        if n and n != 1:
            problems.append(f"{name} called {n} times, expected exactly once")
    if (
        spec.last is not None
        and calls
        and spec.last in calls
        and calls[-1] != spec.last
    ):
        problems.append(f"{spec.last} is not the last root tool call ({calls[-1]})")
    return problems


def extract_metrics(
    raw: dict[str, Any], agent: str | None = None
) -> dict[str, dict[str, Any]]:
    """Return ``{eval_id: {metric: score, "_passed": bool, ...}}`` from an EvalSetResult.

    A case passes when the deterministic tool-use check (``TOOL_SPECS[agent]``)
    passes and every non-informational metric passed, except the LLM tool-use
    rubric, which is advisory for agents with a spec. Unknown agents skip the
    deterministic check and keep the old rule (rubric gating, and a non-PASSED
    ``final_eval_status`` fails). Underscore keys carry the
    verdict: ``_reasons`` (why it failed), ``_tool_check`` (pass/fail/skipped),
    ``_tool_rubric`` ((score, status name) or None).
    """
    result = EvalSetResult.model_validate(raw)
    spec = TOOL_SPECS.get(agent or "")
    out: dict[str, dict[str, Any]] = {}
    for case in result.eval_case_results:
        metrics: dict[str, Any] = {
            m.metric_name: m.score
            for m in case.overall_eval_metric_results
            if m.metric_name in METRICS and m.score is not None
        }
        reasons: list[str] = []
        tool_rubric = None
        for m in case.overall_eval_metric_results:
            if m.eval_status == EvalStatus.INFORMATIONAL or m.metric_name in METRICS:
                continue
            if m.metric_name == TOOL_USE_METRIC:
                tool_rubric = (m.score, m.eval_status.name)
                if spec is not None:
                    continue
            if m.eval_status != EvalStatus.PASSED:
                reasons.append(f"{m.metric_name} is {m.eval_status.name}")
        if spec is None:
            metrics["_tool_check"] = "skipped"
            if not reasons and case.final_eval_status != EvalStatus.PASSED:
                status = EvalStatus(case.final_eval_status).name
                reasons.append(f"final_eval_status is {status}")
        else:
            problems = check_tool_use(root_tool_calls(case, spec.root_author), spec)
            metrics["_tool_check"] = "fail" if problems else "pass"
            reasons += [f"{TOOL_CHECK_ROW}: {p}" for p in problems]
        metrics["_tool_rubric"] = tool_rubric
        metrics["_reasons"] = reasons
        metrics["_passed"] = not reasons
        out[case.eval_id] = metrics
    return out


def _private(key: str) -> bool:
    return key.startswith("_")


def _delta(current: float, base: float) -> float:
    return (current - base) / base


def _rows(
    current: dict[str, dict[str, Any]], baseline: dict[str, dict[str, float]]
) -> tuple[list[str], list[str], list[tuple[str, ...]]]:
    failures: list[str] = []
    warnings: list[str] = []
    rows: list[tuple[str, ...]] = []
    for eval_id in sorted(current):
        case = current[eval_id]
        tool_check = case.get("_tool_check")
        if tool_check in ("pass", "fail"):
            rows.append(
                (
                    eval_id,
                    TOOL_CHECK_ROW,
                    "-",
                    tool_check,
                    "-",
                    "ok" if tool_check == "pass" else "FAIL",
                )
            )
        rubric = case.get("_tool_rubric")
        if rubric is not None:
            score, status_name = rubric
            score_txt = "-" if score is None else f"{score:g}"
            if tool_check in ("pass", "fail"):
                label = f"advisory: {status_name}"
                if (status_name == "PASSED") != (tool_check == "pass"):
                    label += " (disagrees with tool_use_check)"
                    warnings.append(
                        f"{eval_id}/{TOOL_USE_METRIC}: judge {status_name} "
                        f"(score {score_txt}) disagrees with the deterministic "
                        f"{TOOL_CHECK_ROW} ({tool_check}); advisory only"
                    )
            else:
                label = status_name
            rows.append((eval_id, TOOL_USE_METRIC, "-", score_txt, "-", label))
        if not case.get("_passed", False):
            reasons = case.get("_reasons") or ["final_eval_status is not PASSED"]
            failures += [f"{eval_id}: case not passed: {r}" for r in reasons]
            rows.append((eval_id, "case", "PASSED", "not PASSED", "", "FAIL"))
        case_base = baseline.get(eval_id)
        if case_base is None:
            warnings.append(f"{eval_id}: no baseline for this case (not gated)")
        for metric in METRICS:
            if metric not in case:
                continue
            cur = float(case[metric])
            base = None if case_base is None else case_base.get(metric)
            if base is None:
                if case_base is not None:
                    warnings.append(f"{eval_id}/{metric}: no baseline (not gated)")
                rows.append((eval_id, metric, "-", f"{cur:g}", "-", "no baseline"))
                continue
            base = float(base)
            if base <= 0:
                warnings.append(
                    f"{eval_id}/{metric}: baseline is {base:g}, ratio skipped "
                    f"(current {cur:g})"
                )
                rows.append((eval_id, metric, f"{base:g}", f"{cur:g}", "-", "skipped"))
                continue
            delta = _delta(cur, base)
            status = "ok"
            if metric in TOLERANCES and delta > TOLERANCES[metric]:
                status = "FAIL"
                failures.append(
                    f"{eval_id}/{metric}: {cur:g} vs baseline {base:g} "
                    f"({delta:+.1%} > +{TOLERANCES[metric]:.0%})"
                )
            elif metric in WARN_ONLY and delta > WARN_ONLY[metric]:
                status = "WARN"
                warnings.append(
                    f"{eval_id}/{metric}: {cur:g} vs baseline {base:g} "
                    f"({delta:+.1%} > +{WARN_ONLY[metric]:.0%}, warn-only)"
                )
            rows.append(
                (eval_id, metric, f"{base:g}", f"{cur:g}", f"{delta:+.1%}", status)
            )
    return failures, warnings, rows


def compare(
    current: dict[str, dict[str, Any]], baseline_for_agent: dict[str, dict[str, float]]
) -> tuple[list[str], list[str]]:
    """Compare extracted metrics against one agent's baseline -> (failures, warnings)."""
    failures, warnings, _ = _rows(current, baseline_for_agent)
    return failures, warnings


def _markdown(
    agent: str, rows: list[tuple[str, ...]], failures: list[str], warnings: list[str]
) -> str:
    lines = [
        f"### adk eval efficiency gate: `{agent}`",
        "",
        "| case | metric | baseline | current | delta % | status |",
        "|---|---|---|---|---|---|",
        *(f"| {' | '.join(r)} |" for r in rows),
        "",
    ]
    if failures:
        lines += ["**Failures:**", *(f"- {f}" for f in failures), ""]
    if warnings:
        lines += ["**Warnings:**", *(f"- {w}" for w in warnings), ""]
    if not failures:
        lines += ["Result: PASS", ""]
    else:
        lines += ["Result: FAIL", ""]
    return "\n".join(lines)


def _load_result(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text())
    # Legacy ADK history files were double-encoded (a JSON string of JSON).
    if isinstance(data, str):
        data = json.loads(data)
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", required=True, help="agent (app) name")
    parser.add_argument(
        "--baseline",
        default="docs/baselines/eval_efficiency.json",
        help="baseline JSON {agent: {eval_id: {metric: value}}}",
    )
    parser.add_argument(
        "--history-dir",
        default=None,
        help="eval history dir (default: agents/<agent>/.adk/eval_history)",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="write this run's metrics as the agent's baseline (refuses on failed cases)",
    )
    args = parser.parse_args(argv)

    history = Path(
        args.history_dir or Path("agents") / args.agent / ".adk" / "eval_history"
    )
    files = sorted(history.glob(HISTORY_GLOB), key=lambda p: p.stat().st_mtime)
    if not files:
        print(f"error: no {HISTORY_GLOB} under {history}", file=sys.stderr)
        return 2
    newest = files[-1]
    current = extract_metrics(_load_result(newest), agent=args.agent)

    baseline_path = Path(args.baseline)
    all_baselines: dict[str, Any] = (
        json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
    )

    if args.update_baseline:
        failed = sorted(e for e, m in current.items() if not m.get("_passed", False))
        if failed:
            print(
                "error: refusing to update baseline; cases not passed: "
                + ", ".join(failed),
                file=sys.stderr,
            )
            return 1
        all_baselines[args.agent] = {
            eval_id: {k: v for k, v in m.items() if not _private(k)}
            for eval_id, m in current.items()
        }
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(
            json.dumps(all_baselines, indent=2, sort_keys=True) + "\n"
        )
        print(f"updated {baseline_path} [{args.agent}] from {newest.name}")
        return 0

    failures, warnings, rows = _rows(current, all_baselines.get(args.agent, {}))
    report = _markdown(args.agent, rows, failures, warnings)
    print(f"source: {newest}\n")
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

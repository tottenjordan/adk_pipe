"""Pure-stdlib path filter for `.github/workflows/ci-gate.yml`.

Matches changed files against GitHub Actions ``paths:``-style globs (``**``,
``**/``, ``*``, ``?``, leading ``/``, and ``!`` negation) declared in
``.github/ci-paths.json`` so ``ci-gate.yml`` can conditionally trigger each
reusable CI workflow while always reporting a single ``CI Gate`` check.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert a GitHub Actions path-filter glob into a compiled regex."""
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


def matches_paths(rel_path: str, patterns: list[str]) -> bool:
    """Return True if ``rel_path`` matches the ordered glob/negation ``patterns``."""
    matched = False
    for raw in patterns:
        negated = raw.startswith("!")
        pat = (raw[1:] if negated else raw).lstrip("/")
        if glob_to_regex(pat).match(rel_path):
            matched = not negated
    return matched


def _git_rev(ref: str) -> str:
    return subprocess.check_output(["git", "rev-parse", ref], text=True).strip()


def _changed_files(base: str, head: str) -> list[str] | None:
    """Return changed repo-relative paths, or None when base == head (run all)."""
    if _git_rev(base) == _git_rev(head):
        return None
    try:
        out = subprocess.check_output(
            ["git", "diff", "--name-only", f"{base}...{head}"], text=True
        )
    except subprocess.CalledProcessError:
        out = subprocess.check_output(
            ["git", "diff", "--name-only", base, head], text=True
        )
    return [line.strip() for line in out.splitlines() if line.strip()]


def evaluate_suites(
    config: dict[str, list[str]], changed_files: list[str] | None
) -> dict[str, bool]:
    """Return ``{suite: should_run}`` for each suite in ``config``."""
    if changed_files is None:
        return {suite: True for suite in config}
    return {
        suite: any(matches_paths(path, patterns) for path in changed_files)
        for suite, patterns in config.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="Path to ci-paths JSON")
    parser.add_argument("--base", default="origin/main", help="Base ref or SHA")
    parser.add_argument("--head", default="HEAD", help="Head ref or SHA")
    parser.add_argument(
        "--all-true",
        action="store_true",
        help="Emit true for every suite without diffing",
    )
    args = parser.parse_args(argv)

    config: dict[str, list[str]] = json.loads(
        Path(args.config).read_text(encoding="utf-8")
    )
    changed = None if args.all_true else _changed_files(args.base, args.head)
    results = evaluate_suites(config, changed)
    for suite, enabled in results.items():
        print(f"{suite}={'true' if enabled else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

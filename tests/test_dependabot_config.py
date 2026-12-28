"""Guards for .github/dependabot.yml dependency compatibility rules."""

from __future__ import annotations

import tomllib
from pathlib import Path

import yaml
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.version import Version

REPO_ROOT = Path(__file__).resolve().parents[1]
DEPENDABOT_PATH = REPO_ROOT / ".github" / "dependabot.yml"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
UV_LOCK_PATH = REPO_ROOT / "uv.lock"


def _uv_entry() -> dict:
    config = yaml.safe_load(DEPENDABOT_PATH.read_text(encoding="utf-8"))
    for entry in config["updates"]:
        if entry["package-ecosystem"] == "uv" and entry["directory"] == "/":
            return entry
    raise AssertionError("No root uv entry found in .github/dependabot.yml")


def test_dependabot_uv_ignore_blocks_incompatible_fastapi_under_adk_2_10():
    pyproject = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    reqs = [Requirement(dep) for dep in pyproject["project"]["dependencies"]]
    adk_req = next(r for r in reqs if r.name == "google-adk")

    if Version("2.11.0") in adk_req.specifier:
        return

    uv_lock = tomllib.loads(UV_LOCK_PATH.read_text(encoding="utf-8"))
    locked_fastapi = next(
        pkg["version"] for pkg in uv_lock["package"] if pkg["name"] == "fastapi"
    )

    uv_entry = _uv_entry()
    fastapi_specs = [
        SpecifierSet(v)
        for rule in uv_entry.get("ignore", [])
        if rule.get("dependency-name") == "fastapi"
        for v in rule.get("versions", [])
    ]
    assert fastapi_specs, "Expected a fastapi ignore rule in dependabot.yml"

    def _is_ignored(ver: str) -> bool:
        parsed = Version(ver)
        return any(parsed in spec for spec in fastapi_specs)

    assert _is_ignored("0.142.0")
    assert _is_ignored("0.148.0")
    assert _is_ignored("0.149.0")
    assert _is_ignored("0.150.0")
    assert not _is_ignored(locked_fastapi)


def test_dependabot_uv_excludes_derived_requirements_and_crf():
    uv_entry = _uv_entry()
    excludes = set(uv_entry.get("exclude-paths", []))
    assert "requirements.txt" in excludes
    assert "cloud_functions/**" in excludes

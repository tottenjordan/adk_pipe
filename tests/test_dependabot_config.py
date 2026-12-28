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


def _entry(ecosystem: str, directory: str) -> dict:
    config = yaml.safe_load(DEPENDABOT_PATH.read_text(encoding="utf-8"))
    for entry in config["updates"]:
        if entry["package-ecosystem"] == ecosystem and entry["directory"] == directory:
            return entry
    raise AssertionError(
        f"No {ecosystem} entry for {directory} in .github/dependabot.yml"
    )


def _uv_entry() -> dict:
    return _entry("uv", "/")


def _pip_entry() -> dict:
    return _entry("pip", "/cloud_functions/creative_fanout")


def _ignore_rules(entry: dict, dep_name: str) -> list[dict]:
    return [
        rule
        for rule in entry.get("ignore", [])
        if rule.get("dependency-name") == dep_name
    ]


def _is_ignored(rules: list[dict], version: str) -> bool:
    parsed = Version(version)
    specs = [SpecifierSet(v) for rule in rules for v in rule.get("versions", [])]
    return any(parsed in spec for spec in specs)


def test_dependabot_uv_ignore_allows_adk_2_17_and_blocks_adk_3():
    uv_lock = tomllib.loads(UV_LOCK_PATH.read_text(encoding="utf-8"))
    locked_adk = next(
        pkg["version"] for pkg in uv_lock["package"] if pkg["name"] == "google-adk"
    )
    rules = _ignore_rules(_uv_entry(), "google-adk")
    assert rules, "Expected a google-adk ignore rule in dependabot.yml"
    assert not _is_ignored(rules, locked_adk)
    assert _is_ignored(rules, "3.0.0")
    assert _is_ignored(rules, "3.1.0")


def test_dependabot_uv_fastapi_ignore_removed_after_adk_2_11_migration():
    pyproject = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    reqs = [Requirement(dep) for dep in pyproject["project"]["dependencies"]]
    adk_req = next(r for r in reqs if r.name == "google-adk")
    assert not adk_req.specifier.contains("2.10.0")
    assert Version("2.17.1") in adk_req.specifier
    assert _ignore_rules(_uv_entry(), "fastapi") == []


def test_dependabot_uv_google_genai_uses_explicit_version_range():
    uv_lock = tomllib.loads(UV_LOCK_PATH.read_text(encoding="utf-8"))
    locked_genai = next(
        pkg["version"] for pkg in uv_lock["package"] if pkg["name"] == "google-genai"
    )
    rules = _ignore_rules(_uv_entry(), "google-genai")
    assert rules, "Expected a google-genai ignore rule in dependabot.yml"
    # Extras-qualified packages (google-genai[aiohttp]) leave Dependabot's
    # current version blank, so update-types rules never match; versions must be set.
    assert all("update-types" not in rule for rule in rules)
    assert not _is_ignored(rules, locked_genai)
    assert _is_ignored(rules, "3.0.0")
    assert _is_ignored(rules, "3.12.0")


def test_dependabot_cloudevents_capped_in_uv_and_pip():
    for entry in (_uv_entry(), _pip_entry()):
        rules = _ignore_rules(entry, "cloudevents")
        assert rules, (
            f"Expected cloudevents ignore in {entry['package-ecosystem']} entry"
        )
        assert not _is_ignored(rules, "1.12.0")
        assert _is_ignored(rules, "1.13.0")
        assert _is_ignored(rules, "2.2.0")


def test_dependabot_uv_excludes_derived_requirements_and_crf():
    uv_entry = _uv_entry()
    excludes = set(uv_entry.get("exclude-paths", []))
    assert "requirements.txt" in excludes
    assert "cloud_functions/**" in excludes

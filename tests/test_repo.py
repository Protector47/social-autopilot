"""Repository level checks: style rules and shipped examples stay valid."""

from pathlib import Path

import yaml

from social_autopilot.config import parse_config
from social_autopilot.templates import EXAMPLE_CONFIG

ROOT = Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".toml", ".svg", ".json", ".csv", ".txt"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache"}


def iter_text_files():
    for path in ROOT.rglob("*"):
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.parts):
            continue
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            yield path


def test_no_em_or_en_dashes():
    bad = []
    for path in iter_text_files():
        text = path.read_text(encoding="utf-8")
        if "\u2014" in text or "\u2013" in text:
            bad.append(str(path.relative_to(ROOT)))
    assert bad == []


def test_example_config_matches_template():
    shipped = (ROOT / "examples" / "social-autopilot.yaml").read_text(encoding="utf-8")
    assert shipped == EXAMPLE_CONFIG
    parse_config(yaml.safe_load(shipped))


def test_required_files_exist():
    for name in (
        "README.md",
        "LICENSE",
        "CONTRIBUTING.md",
        "SECURITY.md",
        ".gitignore",
        "assets/logo.svg",
        "assets/banner.svg",
        ".github/workflows/ci.yml",
    ):
        assert (ROOT / name).exists(), name


def test_license_holder():
    assert "Copyright (c) 2026 Protector47" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_readme_footer():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Maintained by [Protector47](https://github.com/Protector47)" in readme
    assert "https://www.protector47.com/" in readme

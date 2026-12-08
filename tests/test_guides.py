"""The agent skills ship inside the package as guide files pinned to a plugin commit."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "meshive_mcp"
GUIDES = PACKAGE / "guides"


def _source() -> dict:
    return json.loads((GUIDES / "source.json").read_text(encoding="utf-8"))


def test_source_is_pinned():
    source = _source()
    assert source["repository"] == "https://github.com/meshive/meshive-agent-plugins"
    assert re.fullmatch(r"[0-9a-f]{40}", source["commit"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", source["plugin_version"])


def test_copy_matches_plugin_version():
    version = _source()["plugin_version"]
    skills = sorted((GUIDES / "skills").glob("*/SKILL.md"))
    assert skills
    for path in skills:
        match = re.search(r'^\s+version:\s*"([^"]+)"\s*$', path.read_text(encoding="utf-8"), re.M)
        assert match, f"{path} has no metadata.version"
        assert match.group(1) == version, path


def test_no_evals_in_copy():
    assert not [p for p in GUIDES.rglob("*") if "evals" in p.relative_to(GUIDES).parts]


def test_guides_is_a_data_folder():
    assert not (GUIDES / "__init__.py").exists()


def test_package_data_covers_every_guide_file():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"\[tool\.setuptools\.package-data\]\s*meshive_mcp\s*=\s*\[(.*?)\]", text, re.S)
    assert block, "pyproject.toml has no package-data for meshive_mcp"
    patterns = re.findall(r'"([^"]+)"', block.group(1))
    covered = {p for pattern in patterns for p in PACKAGE.glob(pattern) if p.is_file()}
    shipped = {p for p in GUIDES.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    assert shipped
    assert shipped <= covered, sorted(str(p) for p in shipped - covered)

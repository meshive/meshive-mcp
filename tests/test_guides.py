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


# --- the loader -----------------------------------------------------------------------------------------------------

from meshive_mcp.server import INSTRUCTIONS  # noqa: E402
from meshive_mcp.tools.guides import GUIDES_ROOT, SERVER_RULES_ID, load_guides, source_info  # noqa: E402

IDS = {
    "meshive", "meshive-pod-deploy", "meshive-pod-doctor", "meshive-migrate",
    "meshive-migrate/runpod", "meshive-migrate/vast-ai", "meshive-migrate/code-changes",
    "meshive-migrate/scripts/pack_workspace.sh", "meshive-server-rules",
}


def test_server_rules_is_the_instructions():
    rules = load_guides()[SERVER_RULES_ID]
    assert rules["body"] == INSTRUCTIONS
    assert rules["kind"] == "rules"
    assert rules["title"] == "Meshive server rules"


def test_ids():
    assert set(load_guides()) == IDS


def test_first_is_meshive_and_last_is_rules():
    ids = list(load_guides())
    assert ids[0] == "meshive"
    assert ids[-1] == SERVER_RULES_ID


def test_order_is_skills_by_name_each_followed_by_its_references():
    assert list(load_guides()) == [
        "meshive", "meshive-migrate", "meshive-migrate/code-changes", "meshive-migrate/runpod",
        "meshive-migrate/vast-ai", "meshive-migrate/scripts/pack_workspace.sh", "meshive-pod-deploy",
        "meshive-pod-doctor", "meshive-server-rules",
    ]


def test_entries_are_complete():
    for guide_id, guide in load_guides().items():
        assert set(guide) == {"id", "kind", "title", "description", "body"}
        assert guide["id"] == guide_id
        assert all(guide[k].strip() for k in ("title", "description", "body")), guide_id


def test_skill_fields():
    guide = load_guides()["meshive-migrate"]
    assert guide["kind"] == "skill"
    assert not guide["body"].startswith("---")
    assert guide["body"].lstrip().startswith("# ")
    assert guide["title"] == guide["body"].lstrip().splitlines()[0][2:].strip()
    assert "\n" not in guide["description"]
    assert "name:" not in guide["body"].split("\n\n")[0]


def test_reference_fields():
    guide = load_guides()["meshive-migrate/runpod"]
    assert guide["kind"] == "reference"
    assert guide["title"] == "Runpod to Meshive: inventory, field map and data copy"
    assert guide["description"].startswith("Read-only inventory commands for Runpod")


def test_script_is_a_guide_served_unchanged():
    guide = load_guides()["meshive-migrate/scripts/pack_workspace.sh"]
    path = GUIDES_ROOT / "skills" / "meshive-migrate" / "scripts" / "pack_workspace.sh"
    assert guide["kind"] == "script"
    assert guide["title"] == "pack_workspace.sh"
    assert guide["description"] == path.read_text(encoding="utf-8").splitlines()[1][2:].strip()
    assert guide["body"] == path.read_text(encoding="utf-8")


def test_links_point_to_guide_ids():
    guides = load_guides()
    for guide_id, guide in guides.items():
        if guide["kind"] in ("script", "rules"):
            continue
        assert ".md)" not in guide["body"], guide_id
        for target in re.findall(r"\]\(([^)]*)\)", guide["body"]):
            if re.match(r"https?://", target):
                continue
            assert target.split("#")[0] in IDS or target.startswith("#"), (guide_id, target)


def test_links_are_rewritten_per_form():
    guides = load_guides()
    migrate = guides["meshive-migrate"]["body"]
    assert "](meshive-migrate/runpod" in migrate
    assert "](meshive-migrate/scripts/pack_workspace.sh" in migrate
    assert "](meshive-pod-doctor" in guides["meshive"]["body"]
    assert "](meshive-migrate/runpod" in guides["meshive-migrate/vast-ai"]["body"] or \
        "](meshive-migrate" in guides["meshive-migrate/vast-ai"]["body"]


def test_anchors_survive():
    from meshive_mcp.tools.guides import _rewrite_links
    skill = _rewrite_links("[a](reference/runpod.md#x) [b](../meshive/SKILL.md#y) [c](scripts/p.sh#z) [d](#top)", "meshive-migrate", "skill")
    assert skill == "[a](meshive-migrate/runpod#x) [b](meshive#y) [c](meshive-migrate/scripts/p.sh#z) [d](#top)"
    ref = _rewrite_links("[a](../SKILL.md#x) [b](vast-ai.md#y) [c](../scripts/p.sh) [d](https://x.io/a.md)", "meshive-migrate", "reference")
    assert ref == "[a](meshive-migrate#x) [b](meshive-migrate/vast-ai#y) [c](meshive-migrate/scripts/p.sh) [d](https://x.io/a.md)"


def test_source_info():
    info = source_info()
    assert info["plugin_version"] == _source()["plugin_version"]
    assert info["plugin_commit"] == _source()["commit"]
    from meshive_mcp import __version__
    assert info["server_version"] == __version__


def test_guides_module_is_not_registered_yet():
    text = (PACKAGE / "tools" / "__init__.py").read_text(encoding="utf-8")
    assert "guides" not in text

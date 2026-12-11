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
    "meshive-migrate/runpod", "meshive-migrate/vast-ai", "meshive-migrate/code-changes", "meshive-migrate/comfyui",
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
        "meshive", "meshive-migrate", "meshive-migrate/code-changes", "meshive-migrate/comfyui", "meshive-migrate/runpod",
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


# --- the tool -------------------------------------------------------------------------------------------------------

import json  # noqa: E402

import pytest  # noqa: E402


def _body(result):
    assert result.content and result.content[0].type == "text"
    return json.loads(result.content[0].text)


@pytest.mark.anyio
async def test_guides_lists_without_a_key(mcp_client):
    out = _body(await mcp_client.call_tool("guides", {}))
    assert out["total"] == 10 and len(out["items"]) == 10
    assert out["items"][0]["id"] == "meshive"
    assert set(out["items"][0]) == {"id", "kind", "title", "description"}
    assert re.fullmatch(r"[0-9a-f]{40}", out["plugin_commit"])
    assert out["note"] == "Read one with guide_id."
    assert out["server_version"] and out["plugin_version"]


@pytest.mark.anyio
async def test_guides_serves_the_script_unchanged(mcp_client):
    out = _body(await mcp_client.call_tool("guides", {"guide_id": "meshive-migrate/scripts/pack_workspace.sh"}))
    path = GUIDES_ROOT / "skills" / "meshive-migrate" / "scripts" / "pack_workspace.sh"
    assert out["body"] == path.read_text(encoding="utf-8")


@pytest.mark.anyio
async def test_guides_reads_one(mcp_client):
    ref = _body(await mcp_client.call_tool("guides", {"guide_id": "meshive-migrate/runpod"}))
    assert ref["kind"] == "reference" and "pack_workspace.sh" in ref["body"]
    assert {"id", "title", "description", "plugin_version", "plugin_commit", "server_version"} <= set(ref)
    script = _body(await mcp_client.call_tool("guides", {"guide_id": "meshive-migrate/scripts/pack_workspace.sh"}))
    assert script["kind"] == "script" and "split" in script["body"]
    rules = _body(await mcp_client.call_tool("guides", {"guide_id": SERVER_RULES_ID}))
    assert rules["body"] == INSTRUCTIONS


@pytest.mark.anyio
@pytest.mark.parametrize("guide_id", ["nope", "../../etc/passwd", "meshive-migrate/../x"])
async def test_guides_unknown_id(mcp_client, guide_id):
    result = await mcp_client.call_tool("guides", {"guide_id": guide_id})
    assert result.is_error
    err = _body(result)
    assert err["code"] == "guide_not_found"
    assert err["message"] == f"No guide with id '{guide_id}'."
    assert err["next_step"] == "Call guides without guide_id for the list of ids. Do not guess ids."


@pytest.mark.anyio
async def test_guides_unknown_id_suggests_close_ids(mcp_client):
    err = _body(await mcp_client.call_tool("guides", {"guide_id": "runpod"}))
    assert err["close"] == ["meshive-migrate/runpod"]
    err = _body(await mcp_client.call_tool("guides", {"guide_id": "meshive-migrate/runpod/extra"}))
    assert "meshive-migrate/runpod" in err["close"]


@pytest.mark.anyio
async def test_guides_never_touches_the_filesystem_at_call_time(mcp_client, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the guides are loaded once at import")
    monkeypatch.setattr(Path, "read_text", boom)
    monkeypatch.setattr(Path, "read_bytes", boom)
    monkeypatch.setattr(Path, "open", boom)
    assert _body(await mcp_client.call_tool("guides", {"guide_id": "meshive"}))["kind"] == "skill"
    assert _body(await mcp_client.call_tool("guides", {}))["total"] == 10


@pytest.mark.anyio
async def test_guides_is_listed_first(mcp_client):
    tools = (await mcp_client.list_tools()).tools
    assert tools[0].name == "guides"
    spec = json.dumps(tools[0].model_dump(by_alias=True, exclude_none=True), ensure_ascii=False)
    assert len(spec.encode("utf-8")) <= 2000, len(spec.encode("utf-8"))


@pytest.mark.anyio
async def test_guides_name_real_tools(mcp_client):
    tools = {t.name: t for t in (await mcp_client.list_tools()).tools}
    skills = {k: g for k, g in load_guides().items() if g["kind"] == "skill"}
    assert len(skills) == 4
    for guide_id, guide in skills.items():
        table = re.search(r"^## Tools\n(.*?)(?=^## |\Z)", guide["body"], re.S | re.M)
        assert table, guide_id
        named = re.findall(r"^\|\s*`([a-z_]+)`", table.group(1), re.M)
        assert named, guide_id
        assert set(named) <= tools.keys(), (guide_id, sorted(set(named) - tools.keys()))
        for name, args in re.findall(r"\b([a-z_]+)\(([^)]*)\)", guide["body"]):
            if name not in tools:
                continue
            props = tools[name].input_schema["properties"]
            for arg in re.findall(r"([A-Za-z_]\w*)=", args):
                assert arg in props, (guide_id, name, arg)


@pytest.mark.anyio
async def test_guides_description_points_to_the_first_guide_and_the_full_rules(mcp_client):
    """Clients that cut the server instructions before the Guides line still see the pointer in the tool list."""
    tool = next(t for t in (await mcp_client.list_tools()).tools if t.name == "guides")
    assert "guide `meshive` unless that skill is loaded" in tool.description
    assert "`meshive-server-rules`" in tool.description


# --- scripts/sync_guides.py --check against a throwaway plugin repository ---

import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "test", "GIT_COMMITTER_EMAIL": "test@example.com",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
MANIFEST = "plugins/claude/.claude-plugin/plugin.json"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          env=GIT_ENV).stdout.decode().strip()


def _commit(repo, files, message):
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    _git(repo, "add", "--", *files)
    _git(repo, "commit", "-q", "--no-gpg-sign", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def plugin_repo(tmp_path):
    """A plugin repository on branch real, synced into a copy of the script that has its own guides folder."""
    repo = tmp_path / "plugin"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/real")
    old = _commit(repo, {"README.md": "before skills\n", MANIFEST: '{"version": "0.1.1"}\n'}, "before skills")
    _commit(repo, {"skills/demo/SKILL.md": "# Demo\n", "skills/demo/evals/a.eval.md": "eval\n",
                   MANIFEST: '{"version": "0.2.0"}\n'}, "add skills")
    script = tmp_path / "mcp" / "scripts" / "sync_guides.py"
    script.parent.mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "sync_guides.py", script)

    def sync(*args, source=repo):
        return subprocess.run([sys.executable, str(script), str(source), *args], capture_output=True, text=True,
                              env=GIT_ENV)

    assert sync("real").returncode == 0
    return repo, sync, old


def test_sync_check_passes_on_the_same_commit(plugin_repo):
    _, sync, _ = plugin_repo
    result = sync("real", "--check")
    assert result.returncode == 0 and result.stderr == ""


def test_sync_check_only_warns_when_a_new_commit_leaves_the_skills_alone(plugin_repo, tmp_path):
    repo, sync, _ = plugin_repo
    _commit(repo, {"README.md": "new listing text\n", "skills/demo/evals/a.eval.md": "new eval\n"}, "listing only")
    result = sync("real", "--check")
    assert result.returncode == 0, result.stderr
    assert result.stderr.startswith("warning: source.json records commit") and "the files are the same" in result.stderr
    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "--quiet", "--depth", "1", "--branch", "real", "--single-branch", repo.as_uri(), str(clone))
    shallow = sync("origin/real", "--check", source=clone)
    assert shallow.returncode == 0 and shallow.stderr.startswith("warning:"), shallow.stderr


def test_sync_check_fails_when_a_skill_file_changes(plugin_repo):
    repo, sync, _ = plugin_repo
    _commit(repo, {"skills/demo/SKILL.md": "# Demo, changed\n"}, "change a skill")
    result = sync("real", "--check")
    assert result.returncode == 1 and "guides/skills differs" in result.stderr


def test_sync_check_fails_when_the_plugin_version_changes(plugin_repo):
    repo, sync, _ = plugin_repo
    _commit(repo, {MANIFEST: '{"version": "0.2.1"}\n'}, "bump the version")
    result = sync("real", "--check")
    assert result.returncode == 1
    assert "plugin_version '0.2.0', expected '0.2.1'" in result.stderr and "differs" not in result.stderr


def test_sync_stops_cleanly_without_skills(plugin_repo):
    _, sync, old = plugin_repo
    for args in ((old, "--check"), (old,), ("no-such-ref", "--check")):
        result = sync(*args)
        assert result.returncode == 1 and "Traceback" not in result.stderr, result.stderr
    assert f"No skills/ folder at {old}" in sync(old, "--check").stderr
    assert "no-such-ref is not a commit" in sync("no-such-ref", "--check").stderr

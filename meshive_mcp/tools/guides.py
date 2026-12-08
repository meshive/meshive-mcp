"""Reads the agent skills bundled in meshive_mcp/guides and serves them as guides.

This module only loads files; it registers nothing and has no side effects on import.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .. import __version__
from ..instructions import INSTRUCTIONS

GUIDES_ROOT: Path = Path(__file__).resolve().parents[1] / "guides"
SERVER_RULES_ID = "meshive-server-rules"
FIRST_SKILL = "meshive"

_RULES_DESCRIPTION = "The full instructions this server gives every agent; read them if your client cut them short."
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER.match(text)
    if not match:
        return {}, text
    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith((" ", "\t")):
            fields[key.strip()] = value.strip()
    return fields, text[match.end():].lstrip("\n")


def _rewrite_links(body: str, skill: str, kind: str) -> str:
    """Turn the relative file links of a skill or reference into guide ids; anchors stay."""

    def target_id(target: str) -> str | None:
        if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith(("#", "/")):
            return None
        if kind == "skill":
            if m := re.fullmatch(r"reference/([^/]+)\.md", target):
                return f"{skill}/{m.group(1)}"
            if m := re.fullmatch(r"\.\./([^/]+)/SKILL\.md", target):
                return m.group(1)
            if m := re.fullmatch(r"scripts/([^/]+)", target):
                return f"{skill}/scripts/{m.group(1)}"
        else:
            if target == "../SKILL.md":
                return skill
            if m := re.fullmatch(r"\.\./scripts/([^/]+)", target):
                return f"{skill}/scripts/{m.group(1)}"
            if m := re.fullmatch(r"([^/]+)\.md", target):
                return f"{skill}/{m.group(1)}"
        return None

    def replace(match: re.Match) -> str:
        path, hash_, anchor = match.group(1).partition("#")
        new = target_id(path)
        return match.group(0) if new is None else f"]({new}{hash_}{anchor})"

    return _LINK.sub(replace, body)


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _entry(guide_id: str, kind: str, title: str, description: str, body: str) -> dict[str, str]:
    return {"id": guide_id, "kind": kind, "title": title, "description": description, "body": body}


def load_guides(root: Path = GUIDES_ROOT) -> dict[str, dict[str, str]]:
    """Every guide by id: `meshive` first, the other skills by name (each followed by its references and scripts), then the server rules."""
    skills_dir = root / "skills"
    names = sorted((p.name for p in skills_dir.iterdir() if (p / "SKILL.md").is_file()), key=lambda n: (n != FIRST_SKILL, n))
    guides: dict[str, dict[str, str]] = {}
    for name in names:
        skill_dir = skills_dir / name
        fields, text = _split_frontmatter(_read(skill_dir / "SKILL.md"))
        body = _rewrite_links(text, name, "skill")
        guides[name] = _entry(name, "skill", _first_heading(body), fields.get("description", ""), body)
        for path in sorted((skill_dir / "reference").glob("*.md")):
            text = _read(path)
            lines = text.splitlines()
            guide_id = f"{name}/{path.stem}"
            guides[guide_id] = _entry(guide_id, "reference", _first_heading(text), lines[2].strip() if len(lines) > 2 else "",
                                      _rewrite_links(text, name, "reference"))
        for path in sorted((skill_dir / "scripts").glob("*")):
            if not path.is_file():
                continue
            text = _read(path)
            lines = text.splitlines()
            second = lines[1] if len(lines) > 1 else ""
            guide_id = f"{name}/scripts/{path.name}"
            guides[guide_id] = _entry(guide_id, "script", path.name, second[2:].strip() if second.startswith("# ") else "", text)
    guides[SERVER_RULES_ID] = _entry(SERVER_RULES_ID, "rules", "Meshive server rules", _RULES_DESCRIPTION, INSTRUCTIONS)
    return guides


def source_info() -> dict:
    """Where the bundled guides come from, plus the version of this server."""
    source = json.loads(_read(GUIDES_ROOT / "source.json"))
    return {
        "repository": source["repository"],
        "plugin_version": source["plugin_version"],
        "plugin_commit": source["commit"],
        "server_version": __version__,
    }

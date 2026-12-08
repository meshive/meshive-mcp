#!/usr/bin/env python3
"""Copy the agent skills from the plugin repository into meshive_mcp/guides.

Usage: python scripts/sync_guides.py <plugin-repo-path> <ref> [--check]

The ref is resolved to a full commit SHA and the files are read from that commit, never from the working tree.
Evals are left out. With --check, nothing is written: the exit code is 1 if the recorded copy differs from the
commit it names (or from the commit <ref> resolves to).
"""

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

REPOSITORY = "https://github.com/meshive/meshive-agent-plugins"
PLUGIN_MANIFEST = "plugins/claude/.claude-plugin/plugin.json"
GUIDES = Path(__file__).resolve().parent.parent / "meshive_mcp" / "guides"


def git(repo: str, *args: str) -> bytes:
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True).stdout


def resolve(repo: str, ref: str) -> str:
    sha = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit(f"{ref} did not resolve to a full commit SHA: {sha!r}")
    return sha


def read_skills(repo: str, sha: str) -> dict[str, tuple[bytes, int]]:
    """Return {path relative to skills/: (content, mode)} for every file at the commit, evals excluded."""
    archive = git(repo, "archive", "--format=tar", sha, "skills")
    files: dict[str, tuple[bytes, int]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            rel = Path(member.name).relative_to("skills")
            if "evals" in rel.parts:
                continue
            files[rel.as_posix()] = (tar.extractfile(member).read(), member.mode)
    if not files:
        raise SystemExit(f"No skills found at {sha}")
    return files


def plugin_version(repo: str, sha: str) -> str:
    manifest = json.loads(git(repo, "show", f"{sha}:{PLUGIN_MANIFEST}"))
    version = manifest["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise SystemExit(f"Unexpected plugin version {version!r}")
    return version


def current_copy() -> dict[str, bytes]:
    root = GUIDES / "skills"
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def write(files: dict[str, tuple[bytes, int]], source: dict) -> None:
    root = GUIDES / "skills"
    if root.exists():
        shutil.rmtree(root)
    for rel, (content, mode) in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        path.chmod(0o755 if mode & 0o111 else 0o644)
    (GUIDES / "source.json").write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("repo", help="path to a clone of the plugin repository")
    parser.add_argument("ref", help="branch, tag or commit to copy from")
    parser.add_argument("--check", action="store_true", help="exit 1 if the copy differs from the commit")
    args = parser.parse_args()

    sha = resolve(args.repo, args.ref)
    files = read_skills(args.repo, sha)
    source = {"repository": REPOSITORY, "commit": sha, "plugin_version": plugin_version(args.repo, sha)}

    if args.check:
        recorded = json.loads((GUIDES / "source.json").read_text(encoding="utf-8"))
        problems = []
        if recorded != source:
            problems.append(f"source.json records {recorded}, expected {source}")
        if current_copy() != {rel: content for rel, (content, _) in files.items()}:
            problems.append("guides/skills differs from the files at the commit")
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0

    write(files, source)
    print(f"Copied {len(files)} files from {sha} (plugin {source['plugin_version']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

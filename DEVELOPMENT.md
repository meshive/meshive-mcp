# Development notes

For contributors and anyone running their own deployment: how the server is laid out, how to run the tests, the
rules for tools, and how images are built. Users only need the [README](README.md).

## Layout

| Path | What's in it |
| --- | --- |
| `meshive_mcp/server.py` | Builds the MCP server and the HTTP app: stateless, JSON responses, `/mcp` and `/healthz`. Also holds the instructions every agent receives. |
| `meshive_mcp/tools/` | One module per area, each exposing `register(server)`. `_common.py` has the `meshive_tool` decorator, the annotations and the preview/confirm helpers. |
| `meshive_mcp/client.py`, `meshive_mcp/auth.py` | Builds an SDK client per request from the request's Bearer key, and identifies the calling agent. |
| `meshive_mcp/errors.py` | Turns SDK and network errors into `{code, message, next_step}` for the agent. |
| `meshive_mcp/serialize.py`, `meshive_mcp/money.py` | SDK objects to JSON for the agent: drops `.raw`, hides secrets, and adds `*_display` amounts rounded like the console. |
| `meshive_mcp/paging.py`, `meshive_mcp/workspace.py` | Paging with opaque cursors, and resolving workspace and pod names to IDs. |
| `meshive_mcp/settings.py` | Environment variables (see the README). |

The server is a thin layer over the [`meshive`](https://github.com/meshive/meshive-python) SDK; business rules
live in the API.

## Setup and tests

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
```

To work against an SDK change that isn't on PyPI yet, install both in one call:
`pip install -e ../meshive-python -e ".[dev]"`.

The tests drive the tools through an in-process MCP client and through the HTTP transport, with a fake SDK
client, so they need no network and no API key.

## Rules for tools

- Register a tool with `@meshive_tool(server, "name", title="Human Title", annotations=...)`. The title is
  required; a tool without one fails at import.
- **Confirm before spending or deleting.** A write that spends credit, deletes something or can raise the cost
  takes `confirm` (default `false`). With `confirm=false` it returns an estimate or a summary and changes nothing;
  the agent shows it to the user and calls again with `confirm=true`.
- **Stable operation IDs.** Every write takes `operation_id`. A preview returns one, and the confirmed call and
  every retry reuse it; it becomes the SDK's `Idempotency-Key`. A write is only sent when the call supplies an
  `operation_id`. `operation_status` reads an operation's acceptance record without resubmitting it. The SDK methods
  that get it are listed in `_WRITES` (`meshive_mcp/tools/_common.py`); the writes the server keeps no record of are
  in `_UNRECORDED`. A tool whose only write is unrecorded is registered with `operation_record=False`, so its
  description and retry advice say that a repeated call runs again; one that reveals a secret or issues a command
  anew on every call uses the `REVEAL` annotation (not idempotent).
- **Untrusted text stays data.** Logs, labels, scripts and error text can come from a user's container or from other
  people. Return them as data, and keep the warning in the tool description, in the response and in the server
  instructions.
- **Secrets stay hidden.** Connect passwords are hidden in every response unless the user asks for one pod with
  `show_secrets=true`. Tools that return a password or an install command (`ssh_access`, `connect_storage`,
  `machine_credentials`, `host_install_command`) send no `Idempotency-Key` of their own, so the API never keeps a
  replayable copy of the response; `ssh_access` and `connect_storage` never return the browser-terminal URL, which
  carries the password, and previews never carry a secret. The value of a port access key is handled the same way:
  `create_access_key` and `roll_access_key` return it once, as `access_key` in their confirmed answer, and the
  serializer drops it everywhere else. Each of their calls issues another value, so a call without a clear answer
  (`access_key_outcome_unknown`) is followed by `access_keys`, never by a second call; their previews say so too,
  because the general rule for writes (reuse the operation ID, look the call up with `operation_status`) doesn't
  hold for a call the server keeps no record of.
- **Public ports are locked unless someone decided otherwise.** `create_pod`, `estimate_pod` and `update_pod` pass
  `lock_public_ports` to the SDK on every call (default `true`) and list the outcome as `locked_ports` and
  `open_ports`. A preview that leaves a port open says that anyone who knows the URL gets in, and tells apart who
  decided it: the user (the arguments said so), or the template's author, whose open port is listed as
  `open_by_template` with the argument that locks it and the instruction to ask the user. A lock the server can't
  give (`endpoint_lock_unavailable`) goes back to the user: no tool falls back to open ports. Wherever a locked port
  is shown, the response says that a 401 from it is the lock working, so that an agent doesn't restart or delete the
  pod over it.
- Responses are capped at 1 MiB and lists are paged.
- **Descriptions fit the client's cut.** Claude Code keeps the first 4096 characters of a tool description, so every
  description, with the notes `meshive_tool` appends, stays under that (`tests/test_tools.py` checks it). Put an
  argument's format in its own description (`Annotated[..., Field(description=...)]`), which goes in the input schema.
- When adding or removing a tool, update the tool sets in `tests/test_tools.py`, the tool table in `README.md` and
  `CHANGELOG.md`.

## Guides

`meshive_mcp/guides/` holds the agent skills the server hands out as guides. The text is owned by the public
[meshive-agent-plugins](https://github.com/meshive/meshive-agent-plugins) repository: change a skill there, then
copy it here with the sync script. Don't edit `meshive_mcp/guides/skills/` by hand.

```bash
python scripts/sync_guides.py <path-to-plugin-clone> <ref>            # copy the skills from that commit
python scripts/sync_guides.py <path-to-plugin-clone> <ref> --check    # exit 1 if the copy differs
```

The script resolves `<ref>` to a full commit SHA, reads the files from that commit (not the working tree), leaves
out `evals/`, and records the commit and the plugin version in `meshive_mcp/guides/source.json`. A change that
goes to `dev` is synced from the plugin repository's `dev` commit, and a change that goes to `real` from its `real`
commit, so run `--check` against that branch before merging. `--check` fails when the copied files or the plugin
version differ; a newer commit with the same files (a README or listing change) only prints a warning, so it needs
no re-sync. On pushes to `real` and pull requests into it, CI clones the plugin repository's `real` branch and
fails if `--check` against it fails; the image job then doesn't run on a `real` push, so it publishes no image. The
files ship in the wheel through the `package-data` globs in `pyproject.toml`; a new kind of file under a skill needs
a glob there (`tests/test_guides.py` checks that every file is covered).

## Tool call log

A tool reports an error inside an HTTP 200, so the access log can't show it. The logger `meshive_mcp.requests` writes
one JSON object per `tools/call`:

```json
{"kind": "request", "tool": "pods", "tool_code": "sign_in_required", "status": 401, "duration_ms": 2, "user_agent": "claude-code/2.1"}
```

`tool_code` is there only when the call failed:

| Value | Meaning |
| --- | --- |
| `sign_in_required` | No credentials were sent. |
| `invalid_token` | The token is wrong, expired or revoked. |
| `insufficient_scope` | The token lacks a scope the tool needs. |
| `rate_limited`, `authorization_unavailable` | The authorization service refused or didn't answer the check. |
| `invalid_argument` | The arguments don't fit the tool's schema. |
| `unexpected_error` | The tool crashed; the traceback is in the log. |
| anything else | The `code` the agent got from the tool (`meshive_mcp/errors.py`). `rate_limited` and `invalid_argument` can also come from there. |

A name that isn't one of our tools is logged as `unknown`. Never add arguments, results or error texts to this line:
they can hold user data.

## Images and releases

`dev` is the default branch, and pull requests go there. `real` holds what is deployed in production.

CI runs the tests, builds the image and smoke-tests it. Pushes to `dev` and `real` then publish to Docker Hub as
`meshive/meshive-mcp` (amd64 and arm64):

| Branch | Tags | SDK inside |
| --- | --- | --- |
| `dev` | `:dev`, `:dev-<short sha>` | The meshive-python `dev` commit at build time |
| `real` | `:latest`, `:<version>`, `:real-<short sha>` | The release from PyPI |

`pyproject.toml` pins a range of `meshive` versions. A `real` build checks first that PyPI has a release in that
range, so release the SDK before merging an MCP change that needs it.

Every push to `real` republishes `:latest` and `:<version>` for the version in `meshive_mcp/_version.py`, so a change
that reaches `real` without a version bump overwrites the `:<version>` image with a different commit. Bump the
version in every change that goes to `real`.

To release a version: bump `meshive_mcp/_version.py`, add its `## vX.Y.Z` section to `CHANGELOG.md`, merge to
`real` and wait for the `:<version>` image, then push the tag `vX.Y.Z` on that commit. The Release workflow checks
that the tag matches the package version and creates the GitHub Release with that changelog section as its notes
(`scripts/release-notes.sh`). Pre-release tags such as `v1.1.0rc1` are marked as pre-releases.

## Verifying a deployment

`GET /healthz` returns `version`, `revision` (the MCP commit), `sdk_version` and `sdk_revision` (the SDK commit,
`null` when the SDK came from PyPI). The same revisions are image labels. Record them together with the running
image digest. `status: "ok"` only says the process is up; it doesn't check the API behind it.

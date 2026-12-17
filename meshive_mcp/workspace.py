"""Rules for resolving the workspace argument.

- A given value that is 16 hex characters is used as the id as-is.
- Any other string is treated as a **label** (workspace_name) and its id is looked up — in practice models often put
  the label where the id goes. If not found, `unknown_workspace` is returned with the candidate list.
- "all" means every workspace in list tools (same as the CLI's `pods --all`).
- Omitted: the user's Personal space. On an account without one, the only workspace; an error if there is none, and an
  "ask the user" response with the list if several. Create previews name the workspace and who is billed. List tools
  on an account with a Personal space and others list every workspace instead (reading creates nothing, and what the
  user means may be in any of them).
- A label is looked up in the full list, a Personal space the server leaves out of the default list included. The old name
  of a workspace someone renamed picks nothing: the error says the new name (retiredNames). A workspace whose name
  changed by itself still answers to the old one (`_former_names`), unless another workspace of the user has that name
  now: then nothing is picked either.
The server stores no default (stateless). The model remembers it within the conversation.
"""
from __future__ import annotations

import functools
import inspect
import re
from typing import Any, Awaitable, Callable, TypeVar

from meshive import AsyncMeshive
from meshive.models import Workspace

from .oauth_confirm import resolved
from .errors import invalid_argument, tool_error, translate
from .serialize import to_dict

T = TypeVar("T")

NEEDS_WORKSPACE = "workspace"
ALL = "all"
_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_NO_WORKSPACE_STEP = ("Offer to create one with the create_workspace tool (it costs nothing by itself), or the user can "
                      "add one in the console. A new workspace is usable once the workspaces tool shows it `running`.")


async def _read(fn: Callable[..., Awaitable[T]], *args: Any) -> T:
    """One SDK read for a lookup. Tools call these helpers outside their own `call`, so the SDK's errors (a rejected key,
    a rate limit, an unreachable API) are turned into the same coded ToolError here. Anything translate doesn't know
    still raises, so a bug keeps its traceback."""
    try:
        return await fn(*args)
    except Exception as exc:  # noqa: BLE001 — translate re-raises what it doesn't know
        raise translate(exc) from exc


def _summary(workspaces: list[Workspace]) -> list[dict[str, Any]]:
    """The candidate list for the user, their Personal space first."""
    workspaces = sorted(workspaces, key=lambda w: not _personal([w]))
    return [{"workspace": w.namespace_name, "label": w.workspace_name,
             "personal": bool(_personal([w])),
             "member_role": w.member_role,
             "owner_emails": list(getattr(w, "owner_emails", None) or [])} for w in workspaces]


def _personal(workspaces: list[Workspace]) -> str | None:
    """The user's Personal space id, if the server marks one (isPersonal). Read from the raw item so an older SDK model
    without the field still works."""
    for w in workspaces:
        if getattr(w, "is_personal", None) or (getattr(w, "raw", None) or {}).get("isPersonal"):
            return w.namespace_name
    return None


def _former_names(workspace: Workspace) -> list[str]:
    """Names the workspace still answers to. The server lists them in formerNames, without the ones the user has given
    to another workspace since. A server that doesn't send the field says only what a Personal space was called before
    (previousName). Read from the raw item, so an older SDK model without the fields still works."""
    raw = getattr(workspace, "raw", None) or {}
    if "formerNames" in raw:
        return raw["formerNames"] or []
    previous = raw.get("previousName")
    return [previous] if previous and _personal([workspace]) else []


async def all_workspaces(client: AsyncMeshive) -> list[Workspace]:
    """Every workspace of the user, a Personal space the server leaves out of the default list included. SDKs that
    don't take `include_personal` are asked through their raw reader; a client without either gets the default list."""
    if "include_personal" in inspect.signature(client.list_workspaces).parameters:
        return await client.list_workspaces(include_personal=True)
    raw_get = getattr(client, "_get", None)
    if raw_get is None:
        return await client.list_workspaces()
    return [Workspace.from_dict(d) for d in await raw_get("/workspaces", params={"includePersonal": "true"})]


async def place(client: AsyncMeshive, workspace: str) -> dict[str, Any]:
    """Where a new resource goes and who pays for it, for a confirmation question: `phrase` ("in your Personal space
    (billed to you)", "in workspace 'acme' (billed to ana@example.com)") plus the same facts as fields."""
    found = next((w for w in await _read(all_workspaces, client) if w.namespace_name == workspace), None)
    if found is None:
        return {"phrase": f"in workspace {workspace}", "fields": {}}
    owners = list(getattr(found, "owner_emails", None) or [])
    if _personal([found]):
        return {"phrase": "in your Personal space (billed to you)",
                "fields": {"workspace_name": found.workspace_name, "personal": True, "billed_to": owners}}
    if (getattr(found, "member_role", None) or "").lower() == "billing" and len(owners) <= 1:
        billed = " (billed to you)"
    else:
        billed = f" (billed to {', '.join(owners)})" if owners else ""
    return {"phrase": f"in workspace '{found.workspace_name}'{billed}",
            "fields": {"workspace_name": found.workspace_name, "personal": False, "billed_to": owners}}


def name_key(name: str | None) -> str:
    """Match the server's display-name comparison: lower(trim(name))."""
    return (name or "").strip().lower()


class WorkspaceTargets(list[str]):
    """Workspace ids plus the names already fetched while resolving a list request."""

    def __init__(self, ids: list[str], workspaces: list[Workspace]):
        super().__init__(ids)
        self.names = {w.namespace_name: w.workspace_name for w in workspaces}
        # The caller's role in each workspace, when the server says it.
        self.roles = {w.namespace_name: getattr(w, "member_role", None) for w in workspaces}


def in_workspace(item: Any, workspace: str, targets: WorkspaceTargets) -> dict[str, Any]:
    """Keep call identifiers and add the workspace's display name to each resource row."""
    return {**to_dict(item), "workspace": workspace, "workspace_name": targets.names.get(workspace)}


def _by_label(workspaces: list[Workspace], label: str) -> str:
    wanted = name_key(label)
    hits = [w for w in workspaces if name_key(w.workspace_name) == wanted]
    former = [w for w in workspaces if w not in hits
              and wanted in map(name_key, _former_names(w))]
    retired = [w for w in workspaces if w not in hits
               and wanted in map(name_key, (getattr(w, "raw", None) or {}).get("retiredNames") or [])]
    former = former + retired
    if hits and former:
        names = " or ".join(f"'{w.workspace_name}'" for w in former)      # several: the user has to say which
        raise tool_error("workspace_renamed", f"The user's workspace '{label}' was renamed to {names}, and another of "
                         f"their workspaces is named '{label}' now.",
                         "Nothing was done. Tell the user, ask which of these they mean, and call again with its "
                         "`workspace` id.", workspaces=_summary(former + hits))
    if len(former) == 1 and retired:
        raise tool_error("workspace_renamed", f"The workspace '{label}' was renamed to '{retired[0].workspace_name}'.",
                         "Nothing was done. Tell the user about the new name, and call again with it or the `workspace` "
                         "id if that is the one they mean.", workspaces=_summary(retired))
    hits = hits or former
    if len(hits) == 1:
        return hits[0].namespace_name
    if not hits:
        raise tool_error("unknown_workspace", f"No workspace with id or label '{label}'.",
                         "Use one of the workspaces listed here, by name or id. If unsure, ask the user.",
                         workspaces=_summary(workspaces))
    raise tool_error("ambiguous_workspace", f"'{label}' is a former name of several workspaces." if former else
                     f"Several workspaces are labeled '{label}'.",
                     "Ask the user which one they mean and call again with its `workspace` id.",
                     workspaces=_summary(hits))


@resolved("workspace")
async def resolve(client: AsyncMeshive, workspace: str | None, *, required: bool = True) -> str | dict[str, Any] | None:
    """Return a single workspace id. A needs_input dict if one can't be picked from several.

    With required=False, omission passes through as "not specified" (None) (for tools where omission means something, like templates).
    """
    if workspace is not None and workspace.strip():
        workspace = workspace.strip()
        if _ID_RE.match(workspace):
            return workspace
        if workspace.lower() == ALL:
            raise tool_error("invalid_argument", "This tool does not accept workspace='all'.",
                             "Pass a single workspace id, or omit it.")
        return _by_label(await _read(all_workspaces, client), workspace)
    if not required:
        return None
    workspaces = await _read(all_workspaces, client)
    personal = _personal(workspaces)
    if personal:
        return personal
    if len(workspaces) == 1:
        return workspaces[0].namespace_name
    if not workspaces:
        raise tool_error("no_workspace", "The user has no workspace.", _NO_WORKSPACE_STEP)
    return {
        "needs_input": NEEDS_WORKSPACE,
        "workspaces": _summary(workspaces),
        "next_step": "The user has several workspaces (their Personal space is the one with `personal: true`). Ask "
                     "which one to use and call again with its `workspace` id, or pass workspace='all' to search "
                     "every workspace. Don't pick one for them.",
    }


@resolved("workspace", single_item_list=True)
async def resolve_many(client: AsyncMeshive, workspace: str | None, *, allow_all: bool = True) -> WorkspaceTargets | dict[str, Any]:
    """For list tools: every id for "all", otherwise the single resolve result as a list."""
    workspaces = await _read(client.list_workspaces)
    if workspace is not None and name_key(workspace) == ALL:
        if not allow_all:
            raise tool_error("invalid_argument", "This tool does not accept workspace='all'.",
                             "Pass a single workspace id or name, or omit it.")
        if not workspaces:
            raise tool_error("no_workspace", "The user has no workspace.", _NO_WORKSPACE_STEP)
        return WorkspaceTargets([w.namespace_name for w in workspaces], workspaces)
    value = (workspace or "").strip()
    if value:
        if _ID_RE.match(value):
            one = value
            if all(w.namespace_name != value for w in workspaces):
                workspaces = await _read(all_workspaces, client)  # its name, when it is a Personal space left out
        else:
            workspaces = await _read(all_workspaces, client)
            one = _by_label(workspaces, value)
    elif allow_all and len(workspaces) > 1 and _personal(workspaces):
        # Reading creates nothing, and what the user means may be in any of their workspaces — list them all rather
        # than asking. Tools that pass allow_all=False ask like `resolve`.
        return WorkspaceTargets([w.namespace_name for w in workspaces], workspaces)
    elif not allow_all and _personal(everything := await _read(all_workspaces, client)):
        workspaces, one = everything, _personal(everything)
    elif len(workspaces) == 1:
        one = workspaces[0].namespace_name
    elif not workspaces:
        raise tool_error("no_workspace", "The user has no workspace.", _NO_WORKSPACE_STEP)
    else:
        return {"needs_input": NEEDS_WORKSPACE, "workspaces": _summary(workspaces),
                "next_step": "Ask the user which workspace to use (their Personal space is the one with "
                             "`personal: true`), then call again with its `workspace` id. Don't pick one for them."}
    return WorkspaceTargets([one], workspaces)


@resolved("workspace")
async def resolve_target(client: AsyncMeshive, workspace: str, *, confirm: bool) -> str:
    """For tools that change the workspace itself (update_workspace, delete_workspace). Unlike `resolve`, nothing is picked
    for the caller: a blank value is refused even when the user has one workspace. A label works on the preview only: it
    stops resolving once the workspace is renamed or deleted, so a confirmed call and its retries go by the id."""
    workspace = (workspace or "").strip()
    if not workspace:
        raise invalid_argument("`workspace` is required — pass the workspace's id or label. This tool never picks one.")
    if _ID_RE.match(workspace):
        return workspace
    if confirm:
        raise tool_error("invalid_argument", f"confirm=true needs the workspace id, not the label '{workspace}'.",
                         "Nothing was sent. Use the id in the preview's `workspace` field in place of the label (call "
                         "without confirm to get it), and keep that id for every retry.")
    return _by_label(await _read(all_workspaces, client), workspace)


def needs_input(value: Any) -> bool:
    return isinstance(value, dict) and "needs_input" in value


_POD_NAME_RE = re.compile(r"^[0-9a-f]{16}-\d+$")
# Whether the installed SDK's list_pods takes `name` (a pod being created or whose creation failed, by display name).
_LIST_PODS_BY_NAME = "name" in inspect.signature(AsyncMeshive.list_pods).parameters


def _is_downloader(pod: Any) -> bool:
    """System pod for asset preparation. Its label (user_alias) is empty."""
    return bool(getattr(pod, "raw", {}).get("isDownloader"))


@resolved("pod")
async def resolve_pod(client: AsyncMeshive, workspace: str, pod: str, *, confirm: bool = False,
                      not_found_step: str = "") -> str:
    """If `pod` is a pod_name (16 hex + "-N") it's used as-is; otherwise it's treated as a label (user_alias) and looked up in the list.
    Observed (2026-09-09): a model looked up a pod it had just created by label, got not_found, and scanned the list again.

    With confirm=True a display name is refused: between a preview and its confirmation the name can move to another
    pod (renamed, or deleted and taken by a new pod), and the confirmed write must reach the pod the user saw.

    `not_found_step` is added to the next_step of a name that matches no pod (a filter that also finds deleted pods
    says how to name one)."""
    pod = (pod or "").strip()
    if not pod:
        # An empty string passed as a label matched the **system downloader pod**, whose user_alias is empty, so stop/delete/logs
        # went to that pod. A missing argument is cut off here.
        raise invalid_argument("`pod` is required — pass a pod_name or the pod's display name.")
    if _POD_NAME_RE.match(pod):
        return pod
    pods = await _read(client.list_pods, workspace)
    if confirm:
        # Exact ids in another format (older servers) still confirm; a display name never does.
        if any(p.pod_name == pod for p in pods):
            return pod
        # Previewing again by name could reach another pod with a question that reads the same, so the user's yes
        # isn't carried over to a new preview.
        raise tool_error("invalid_argument", "confirm=true needs the pod's pod_name, not its display name.",
                         "Nothing was sent. Call again with `pod` set to the `pod_name` returned by the preview the "
                         "user agreed to, keeping the operation_id and the other arguments. If you don't have that "
                         "pod_name, preview again and ask the user again: the name may belong to another pod now.")
    # Downloaders are left out of label matching too — they were already left out of the candidate list, only matching was off.
    hits = [p for p in pods if not _is_downloader(p) and name_key(p.user_alias) == name_key(pod)]
    if len(hits) == 1:
        return hits[0].pod_name
    candidates = [{"pod_name": p.pod_name, "name": p.user_alias, "status": p.status} for p in (hits or pods)
                  if not _is_downloader(p)]
    if not hits:
        # The list has only pods that exist. A pod still being created, or whose creation failed a moment ago, is
        # found by its name in a second lookup on servers and SDKs that support it.
        if _LIST_PODS_BY_NAME:
            named = await _read(functools.partial(client.list_pods, workspace, name=pod))
            if len(named) == 1:
                return named[0].pod_name
        raise tool_error("not_found", f"No pod named '{pod}' in the selected workspace.",
                         " ".join(filter(None, ("Use one of the `pod_name` values listed here, or call the pods tool.",
                                                not_found_step))), pods=candidates)
    raise tool_error("ambiguous_pod", f"Several pods are named '{pod}'.",
                     "Ask the user which one and call again with its `pod_name`.", pods=candidates)


@resolved("storage")
async def resolve_storage(client: AsyncMeshive, workspace: str, storage: str, *, confirm: bool = False) -> str:
    """Accept a storage id or resolve its display name within the selected workspace."""
    if not isinstance(storage, str):
        raise invalid_argument("`storage` must be a pv_name or display-name string.")
    storage = (storage or "").strip()
    if not storage:
        raise invalid_argument("`storage` is required — pass a pv_name or the storage's display name.")
    if _ID_RE.match(storage):
        return storage
    storages = await _read(client.list_storages, workspace)
    # Exact ids also support volumes made by older servers with a different id format.
    if any(s.pv_name == storage for s in storages):
        return storage
    hits = [s for s in storages if name_key(s.user_alias) == name_key(storage)]
    if not hits and re.fullmatch(r"pv-[a-zA-Z0-9-]+", storage):
        # Older server ids remain usable after deletion too, for idempotent retries.
        return storage
    if confirm:
        raise tool_error("invalid_argument", "confirm=true needs the storage's pv_name, not its display name.",
                         "Nothing was sent. Call without confirm to preview by name, then use the returned pv_name "
                         "for confirmation and every retry so a renamed or deleted volume cannot change the target.")
    if len(hits) == 1:
        return hits[0].pv_name
    candidates = [{"pv_name": s.pv_name, "name": s.user_alias, "status": s.status} for s in (hits or storages)]
    if not hits:
        raise tool_error("not_found", f"No storage named '{storage}' in the selected workspace.",
                         "Use a storage name or a `pv_name` from the storages tool.", storages=candidates)
    raise tool_error("ambiguous_storage", f"Several storage volumes are named '{storage}'.",
                     "Ask the user which one and call again with its `pv_name`.", storages=candidates)

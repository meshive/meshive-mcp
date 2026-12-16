"""Tool arguments that take a resource's name as well as its id.

Every tool goes through `resolve_arguments` (tools/_common.py) before it runs, so a tool body only ever sees ids. An id
costs no lookup. A name is looked up in the tool's `workspace` (omitted: the user's Personal space) and must match
exactly one resource; nothing is guessed.

With confirm=true the resource a tool changes has to be given by id: between a preview and its confirmation a name can
move to another resource, and the write must reach the one the user saw. What a tool only refers to (a template, a
saved token) may stay a name.

Pods, storage and workspaces have their own rules in workspace.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from .errors import tool_error, translate

Fetch = Callable[[Any, str, "str | None"], Awaitable[Any]]


def name_key(name: Any) -> str:
    return str(name or "").strip().lower()


def _one(method: str, attribute: str, *, workspace: bool = True) -> Fetch:
    """Kinds the API returns one at a time: it looks the name up, and the answer carries the id."""
    async def fetch(client: Any, name: str, ws: str | None) -> Any:
        found = await getattr(client, method)(name, **({"workspace": ws} if workspace and ws else {}))
        return getattr(found, attribute)
    return fetch


def _listed(method: str, attribute: str, label: str, what: str, *, workspace: bool = True) -> Fetch:
    """Kinds that are only listed: the name is matched here."""
    async def fetch(client: Any, name: str, ws: str | None) -> Any:
        rows = await getattr(client, method)(*([ws] if workspace else []))
        hits = [row for row in rows if name_key(getattr(row, label)) == name_key(name)]
        if len(hits) == 1:
            return getattr(hits[0], attribute)
        candidates = [{"id": getattr(row, attribute), "name": getattr(row, label)} for row in (hits or rows)][:50]
        if hits:
            raise tool_error("ambiguous_name", f"Several {what}s are named '{name}'.",
                             "Ask the user which one they mean and call again with its id.", candidates=candidates)
        raise tool_error("not_found", f"No {what} is named '{name}' in the selected workspace.",
                         "Use one of the names or ids listed here, or pass the workspace it is in.",
                         candidates=candidates)
    return fetch


@dataclass(frozen=True)
class Kind:
    fetch: Fetch
    is_id: re.Pattern[str]
    number: bool = False


_NUMBER = re.compile(r"\d+")
KINDS: dict[str, Kind] = {
    "task": Kind(_one("get_task", "task_id"), re.compile(r"task_\w+")),
    "asset": Kind(_one("get_asset", "asset_id"), re.compile(r"asset_\w+")),
    "machine": Kind(_one("get_machine", "machine_id", workspace=False), re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")),
    "serving": Kind(_one("get_serving", "serving_id"), _NUMBER, True),
    "template": Kind(_one("get_template", "template_id"), _NUMBER, True),
    "model": Kind(_listed("list_models", "registration_id", "name", "model"), _NUMBER, True),
    "webhook": Kind(_listed("list_webhooks", "webhook_id", "label", "webhook"), _NUMBER, True),
    "inference_key": Kind(_listed("list_inference_keys", "key_id", "name", "inference key"), _NUMBER, True),
    "hf_token": Kind(_listed("list_hf_tokens", "token_id", "label", "Hugging Face token"), _NUMBER, True),
    "civitai_key": Kind(_listed("list_civitai_keys", "token_id", "label", "CivitAI key"), _NUMBER, True),
    "bucket": Kind(_listed("list_storage_credentials", "credential_id", "label", "bucket connection"), _NUMBER, True),
    "registry_login": Kind(_listed("list_registry_logins", "registry_login_id", "label", "registry login"), _NUMBER, True),
    "secret": Kind(_listed("list_secrets", "secret_id", "name", "secret"), _NUMBER, True),
    "invite": Kind(_listed("list_invites", "invite_id", "user", "invite"), _NUMBER, True),
    "api_key": Kind(_listed("list_api_keys", "key_id", "name", "API key", workspace=False), _NUMBER, True),
}

# argument -> (kind, the tool changes this resource)
ARGUMENTS: dict[str, tuple[str, bool]] = {
    "task": ("task", True), "tasks": ("task", True), "asset": ("asset", True), "machine": ("machine", True),
    "serving": ("serving", True), "webhook": ("webhook", True), "registration_id": ("model", True),
    "invite": ("invite", True), "template": ("template", False), "template_id": ("template", False),
    "model_registration_id": ("model", False), "hf_token_id": ("hf_token", False),
    "civitai_key_id": ("civitai_key", False), "registry_login_id": ("registry_login", False),
    "bucket": ("bucket", False), "output_bucket": ("bucket", False), "key": ("api_key", False),
}
# Arguments whose kind depends on the tool.
BY_TOOL: dict[tuple[str, str], tuple[str, bool]] = {
    ("delete_template", "template_id"): ("template", True),
    ("save_template", "template_id"): ("template", True),
    ("roll_inference_key", "key_id"): ("inference_key", True),
    ("revoke_inference_key", "key_id"): ("inference_key", True),
}
# Values these arguments take that are not names.
_LITERALS = {"managed"}


def _argument(tool: str, name: str, arguments: dict[str, Any]) -> tuple[str, bool] | None:
    if name == "credential_id":                      # delete_credential, source_credentials: `kind` says which
        kind = arguments.get("kind")
        return (kind, True) if kind in KINDS else None
    return BY_TOOL.get((tool, name)) or ARGUMENTS.get(name)


async def resolve_arguments(tool: str, arguments: dict[str, Any], open_client: Callable[[], Any]) -> None:
    """Replace names with ids in `arguments`, in place."""
    wanted = []
    for name, value in arguments.items():
        found = _argument(tool, name, arguments)
        if found is None:
            continue
        kind, changes = found
        for position, item in enumerate(value if isinstance(value, list) else [value]):
            if not isinstance(item, str) or not item.strip() or item in _LITERALS:
                continue
            text = item.strip()
            if KINDS[kind].is_id.fullmatch(text):
                new: Any = int(text) if KINDS[kind].number else text
            else:
                if changes and arguments.get("confirm") is True:
                    raise tool_error("invalid_argument", f"confirm=true needs the id of '{text}', not its name.",
                                     f"Nothing was sent. Call again with `{name}` set to the id the preview returned, "
                                     "keeping the operation_id and the other arguments. Without that id, preview again "
                                     "and ask the user again: the name may belong to something else now.")
                new = None
            wanted.append((name, position if isinstance(value, list) else None, kind, text, new))
    if not wanted:
        return
    names = [entry for entry in wanted if entry[4] is None]
    ids: dict[tuple[str, str], Any] = {}
    if names:
        workspace = arguments.get("workspace")
        workspace = workspace.strip() if isinstance(workspace, str) and workspace.strip() else None
        if workspace is not None and workspace.lower() == "all":
            raise tool_error("invalid_argument", "A name can't be looked up in workspace='all'.",
                             "Pass the workspace it is in, or its id.")
        async with open_client() as client:
            for _, _, kind, text, _ in names:
                if (kind, text) not in ids:
                    try:
                        ids[kind, text] = await KINDS[kind].fetch(client, text, workspace)
                    except Exception as exc:  # noqa: BLE001 - translate re-raises what it doesn't know
                        raise translate(exc) from exc
    for name, position, kind, text, new in wanted:
        value = ids[kind, text] if new is None else new
        if position is None:
            arguments[name] = value
        else:
            arguments[name] = [*arguments[name][:position], value, *arguments[name][position + 1:]]

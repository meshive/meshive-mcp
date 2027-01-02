"""Write tools — storage (write scope)."""
from __future__ import annotations

import inspect
import json
import math
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .. import money
from ..client import meshive_client
from ..errors import invalid_argument, tool_error
from ..serialize import to_dict
from ..workspace import needs_input, place, resolve, resolve_storage
from ._common import CREATE, DESTRUCTIVE, MUTATE, REVEAL, call, meshive_tool, preview, price_change
from ._common import STORAGE_ARG_CONFIRM

# How long connect_storage waits for the storage to be ready. Hosted MCP requests sit behind a proxy that ends calls
# after about 100 seconds, so a call never waits longer than this and tells the agent to call again instead.
_CONNECT_WAIT_DEFAULT = 60.0
_CONNECT_WAIT_MAX = 90.0
# The smallest network storage volume, in GiB (the console's and the server's minimum).
_MIN_SIZE_GB = 10
_SIZE_MODES = ("fixed", "flexible")
_FLEXIBLE_NOTE = ("Flexible storage starts at 10 GiB and grows as it fills, up to its max size if it has one; it is "
                  "billed at its current size, so the hourly price rises as it grows.")


def _size_mode(value: str | None) -> str | None:
    if value is None:
        return None
    mode = value.strip().lower()
    if mode not in _SIZE_MODES:
        raise invalid_argument(f'`size_mode` must be "fixed" or "flexible"; {value!r} was given.')
    return mode


def _max_text(max_size_gb: int | None) -> str:
    return f"up to {max_size_gb} GiB" if max_size_gb else "with no max size"


def _check_sdk(method: Any, kwargs: dict[str, Any]) -> None:
    """An SDK from before flexible storage has no size_mode/max_size_gb: say so instead of failing on the call."""
    if not {"size_mode", "max_size_gb"} & kwargs.keys():
        return
    params = inspect.signature(method).parameters
    if "size_mode" not in params and not any(p.kind is p.VAR_KEYWORD for p in params.values()):
        raise tool_error("flexible_size_unavailable",
                         "This MCP server runs a Meshive SDK without flexible storage.",
                         "Use a fixed `size_gb` instead (leave out `size_mode`, `max_size_gb` and `no_max_size`).")

_SSH_NOTE = ("This password opens a shell with access to the files on this storage. Give it only to the user who "
             "asked; never run the command yourself or put the password in files, commits or other tools. It expires in "
             "a few minutes and a new confirmed call issues a new one.")


def _storage_preview(kind: str, storage: str, payload: dict[str, Any], question: str) -> dict[str, Any]:
    out = preview(kind, {**payload, "pv_name": storage}, question)
    out["next_step"] += (" Set `storage` to the returned `pv_name` for confirmation and every retry; "
                         "display names can change or be reused.")
    return out


def _volume_size(mib: Any) -> str:
    """Volume size (MiB) → the same notation as the CLI and console: GiB, or MiB under 1 GiB (a 1 GiB encrypted volume minus the LUKS header ≈ 1008 MiB).
    Putting GB on a MiB number turns a 100 GiB volume into '102400.0 GB'."""
    try:
        raw = float(mib)
    except (TypeError, ValueError):
        return "size unknown"
    if not math.isfinite(raw):
        return "size unknown"
    if 0 < raw < 1024:
        return f"{raw:.0f} MiB"
    gib = raw / 1024
    return f"{gib:,.0f} GiB" if gib >= 10 or gib == int(gib) else f"{gib:.1f} GiB"


def register(server: MCPServer) -> None:
    @meshive_tool(server, "create_storage", title="Create Storage", annotations=CREATE, arg_docs={
        "name": "Display name of the new volume.",
        "size_gb": 'Capacity in GiB, at least 10. Leave it out when size_mode is "flexible".',
        "size_mode": ('"fixed" (default): the size you set. "flexible": starts at 10 GiB, grows as it fills and is '
                      "billed at its current size."),
        "max_size_gb": 'With size_mode "flexible": the most it may grow to, in GiB. Leave it out for no max size.',
        "storage_type": 'Leave it "nfs"; "hostPath" is refused.',
        "disk_type": "Accepted for compatibility and ignored.",
        "encrypted": "true turns on at-rest encryption.",
        "region": "Accepted for compatibility and ignored.",
        "max_price_per_hour": "Cap on the hourly price in USD; a higher price is refused.",
        "usage_warning": ("Emails the user when the volume fills past `usage_warning_threshold`. Leave it out for "
                          "the server's default (on); false turns it off."),
        "usage_warning_threshold": "Fill level from 0 to 1 that triggers the usage warning (default 0.9).",
    })
    async def create_storage(ctx: Context[Any, Any], name: str, size_gb: int | None = None,
                             workspace: str | None = None,
                             storage_type: str = "nfs", disk_type: str = "NVMe", encrypted: bool = False,
                             region: str | None = None, max_price_per_hour: float | None = None,
                             usage_warning: bool | None = None, usage_warning_threshold: float | None = None,
                             size_mode: str | None = None, max_size_gb: int | None = None,
                             confirm: bool = False, operation_id: str | None = None) -> dict[str, Any]:
        """Create a network (nfs) storage volume of `size_gb` GiB (at least 10, like the console) that any pod in the
        workspace can attach. It is billed hourly by capacity for as long as it exists, mounted or not.
        With confirm=false (default) it only returns the estimate; call again with confirm=true after the user agreed.
        `encrypted` turns on at-rest encryption. `usage_warning` warns the user when the volume fills past
        `usage_warning_threshold` (0-1, default 0.9 = 90% full), like the console's usage warning.
        size_mode="flexible" (instead of `size_gb`) makes a volume that starts at 10 GiB, grows as it fills and is
        billed at its current size, up to `max_size_gb` if set; the estimate is its starting price. When the server
        doesn't offer it, the call fails with flexible_size_unavailable.
        Local storage can't be created on its own: create it together with a pod through create_pod `local_volumes`.
        The volume appears in the storages tool shortly after; attach it to a pod with create_pod `volumes`."""
        mode = _size_mode(size_mode)
        flexible = mode == "flexible"
        if flexible:
            if size_gb is not None:
                raise invalid_argument('`size_gb` can\'t be set when `size_mode` is "flexible": the volume starts at '
                                       "10 GiB and grows as it fills. Use `max_size_gb` to cap it.")
        else:
            if size_gb is None:
                raise invalid_argument('`size_gb` is required unless `size_mode` is "flexible".')
            if max_size_gb is not None:
                raise invalid_argument('`max_size_gb` applies only when `size_mode` is "flexible".')
            if size_gb < _MIN_SIZE_GB:
                # The server's own refusal names its field (sizeGb); this one names the argument, and nothing is sent.
                raise invalid_argument(f"`size_gb` must be at least {_MIN_SIZE_GB} (GiB); {size_gb} was given.")
        # disk_type and region are ignored by the server, so they are accepted here and not sent.
        kwargs: dict[str, Any] = dict(storage_type=storage_type, encrypted=encrypted,
                                      max_price_per_hour=max_price_per_hour)
        # The usage warning is sent only when given, so the server's defaults (on, 0.9) apply otherwise.
        if usage_warning is not None:
            kwargs["usage_warning"] = usage_warning
        if usage_warning_threshold is not None:
            kwargs["usage_warning_threshold"] = usage_warning_threshold
        # Sent only when given, so a fixed-size call works with an SDK from before flexible storage.
        if mode is not None:
            kwargs["size_mode"] = mode
        if max_size_gb is not None:
            kwargs["max_size_gb"] = max_size_gb
        async with meshive_client(ctx) as client:
            _check_sdk(client.create_storage, kwargs)
            ws = await resolve(client, workspace)
            if needs_input(ws):
                return ws
            if not confirm:
                est = await call(client.estimate_storage, name, size_gb, workspace=ws, **kwargs)
                threshold = usage_warning_threshold if usage_warning_threshold is not None else 0.9
                where = await place(client, ws)
                if flexible:
                    what = (f"flexible network ({est.storage_type}) storage '{name}' {where['phrase']}, starting at "
                            f"{est.size_gb or 10} GiB and growing as it fills {_max_text(max_size_gb)}, at "
                            f"{money.hourly(est.price_per_hour)}/hour to start (billed at its current size)")
                    warning = " It emails the user if it can't grow."
                else:
                    what = (f"{size_gb} GiB network ({est.storage_type}) storage '{name}' {where['phrase']} at "
                            f"{money.hourly(est.price_per_hour)}/hour")
                    warning = ("" if usage_warning is False
                               else f" A usage warning is sent when it is {threshold:.0%} full.")
                out = preview("create_storage", {"estimate": to_dict(est), "workspace": ws, **where["fields"],
                                                 "name": name}, f"Create {what}?{warning}")
                if flexible:
                    out["note"] = _FLEXIBLE_NOTE
                return out
            created = await call(client.create_storage, name, size_gb, workspace=ws, **kwargs)
        out = to_dict(created)
        out["next_step"] = (f"Storage '{name}' is being created (transaction {created.transaction_id}). Poll "
                            f"transactions with transaction_id={created.transaction_id} until status is done or failed "
                            "(the list shows a storage operation only for its first 3 minutes), and find its pv_name "
                            "in the storages tool once it is `running`.")
        return out

    @meshive_tool(server, "delete_storage", title="Delete Storage", annotations=DESTRUCTIVE, arg_docs={
        "storage": STORAGE_ARG_CONFIRM,
    })
    async def delete_storage(ctx: Context[Any, Any], storage: str, workspace: str | None = None,
                             confirm: bool = False, operation_id: str | None = None) -> dict[str, Any]:
        """Delete a storage volume and all data on it.
        With confirm=false (default) it only returns what would be deleted (including pods that still mount it);
        call again with confirm=true after the user agreed. Volumes mounted by a user pod are refused (storage_in_use)."""
        async with meshive_client(ctx) as client:
            ws = await resolve(client, workspace)
            if needs_input(ws):
                return ws
            storage = await resolve_storage(client, ws, storage, confirm=confirm)
            if not confirm:
                current = await call(client.get_storage, storage, ws)
                return _storage_preview("delete_storage", storage, {"storage": to_dict(current), "workspace": ws},
                               f"Delete storage '{current.user_alias or storage}' ({_volume_size(current.total_size)}, "
                               f"{len(current.linked_pods)} linked pod(s))? All data on it is lost.")
            result = await call(client.delete_storage, storage, ws)
        out = to_dict(result)
        out["next_step"] = "Deletion was accepted. The volume disappears from the storages list within a minute."
        return out

    @meshive_tool(server, "update_storage", title="Edit Storage", annotations=MUTATE, arg_docs={
        "storage": STORAGE_ARG_CONFIRM,
        "name": "New display name.",
        "size_gb": "New capacity in GiB. Storage can grow but never shrink. Not for flexible storage.",
        "usage_warning": "Turns the usage warning on or off.",
        "usage_warning_threshold": "Fill level from 0 to 1 that triggers the usage warning (default 0.9).",
        "size_mode": ('"flexible": grows as it fills from now on, billed at its current size. "fixed": stops growing '
                      "and keeps the size it has now."),
        "max_size_gb": "A flexible volume's max size in GiB, at least its current size.",
        "no_max_size": "true removes a flexible volume's max size.",
    })
    async def update_storage(ctx: Context[Any, Any], storage: str, workspace: str | None = None,
                             name: str | None = None, size_gb: int | None = None, usage_warning: bool | None = None,
                             usage_warning_threshold: float | None = None, size_mode: str | None = None,
                             max_size_gb: int | None = None, no_max_size: bool = False, confirm: bool = False,
                             operation_id: str | None = None) -> dict[str, Any]:
        """Change a storage volume like the console's Edit: rename it (`name`), grow it (`size_gb`, in GiB) or set its
        usage warning (`usage_warning` on/off, `usage_warning_threshold` 0-1). Pass only what changes.
        `size_mode` switches it between "fixed" and "flexible" (grows as it fills, billed at its current size) without
        changing its size; `max_size_gb` sets a flexible volume's max size and `no_max_size` removes it. A flexible
        volume can't take `size_gb` (flexible_size_set): it grows by itself.
        Storage can grow but never shrink (storage_cannot_shrink), and growing raises its hourly price, which is billed
        for as long as the volume exists.
        With confirm=false (default) it only returns the estimate (new and current size and hourly price) and changes
        nothing; call again with confirm=true after the user agreed. Growing runs asynchronously; renaming and the
        usage warning apply right away."""
        mode = _size_mode(size_mode)
        if max_size_gb is not None and no_max_size:
            raise invalid_argument("Pass `max_size_gb` or `no_max_size`, not both.")
        if mode == "fixed" and (max_size_gb is not None or no_max_size):
            raise invalid_argument('`max_size_gb` and `no_max_size` apply only to flexible storage.')
        kwargs = {k: v for k, v in dict(name=name, size_gb=size_gb, usage_warning=usage_warning,
                                        usage_warning_threshold=usage_warning_threshold, size_mode=mode,
                                        max_size_gb=max_size_gb).items() if v is not None}
        if no_max_size:
            kwargs["max_size_gb"] = None      # sent as null: no max size
        if not kwargs:
            raise invalid_argument("Pass at least one of `name`, `size_gb`, `usage_warning`, "
                                   "`usage_warning_threshold`, `size_mode`, `max_size_gb` or `no_max_size`.")
        async with meshive_client(ctx) as client:
            _check_sdk(client.update_storage, kwargs)
            ws = await resolve(client, workspace)
            if needs_input(ws):
                return ws
            storage = await resolve_storage(client, ws, storage, confirm=confirm)
            if not confirm:
                current = await call(client.get_storage, storage, ws)
                est = await call(client.estimate_storage_update, storage, ws, **kwargs)
                parts = []
                if name is not None:
                    parts.append(f"rename it to '{est.name or name}'")
                if size_gb is not None:
                    new_size = est.size_gb if est.size_gb is not None else size_gb
                    if new_size == est.current_size_gb:
                        parts.append(f"keep it at {new_size} GiB")
                    else:
                        parts.append((f"grow it from {est.current_size_gb} GiB to {new_size} GiB"
                                      if est.current_size_gb is not None else f"grow it to {new_size} GiB")
                                     + " (it can't shrink again)")
                if mode == "flexible":
                    # What was asked for; otherwise the max size the storage keeps (the estimate's).
                    cap = (max_size_gb if max_size_gb is not None
                           else None if no_max_size else getattr(est, "flexible_max_size_gb", None))
                    parts.append("let it grow as it fills " + _max_text(cap) + " (billed at its current size)")
                elif mode == "fixed":
                    parts.append("stop it growing and keep its current size")
                elif max_size_gb is not None or no_max_size:
                    parts.append(f"let it grow {_max_text(max_size_gb)}")
                if usage_warning is not None or usage_warning_threshold is not None:
                    on = est.usage_warning if est.usage_warning is not None else usage_warning is not False
                    threshold = next(t for t in (est.usage_warning_threshold, usage_warning_threshold, 0.9)
                                     if t is not None)
                    parts.append(f"warn when it is {threshold:.0%} full" if on else "turn its usage warning off")
                label = current.user_alias or storage
                return _storage_preview("update_storage", storage, {"estimate": to_dict(est), "workspace": ws, "storage": storage},
                               f"Update storage '{label}': {', '.join(parts)}?" + price_change(est))
            result = await call(client.update_storage, storage, ws, **kwargs)
        out = to_dict(result)
        tx = result.transaction_id
        out["next_step"] = (f"Growing the volume runs asynchronously (transaction {tx}): poll transactions with "
                            f"transaction_id={tx} until status is done or failed (the list shows a storage operation "
                            "only for its first 3 minutes); the storages tool shows the new size when it is done."
                            if tx is not None else "Saved; the change applies right away.")
        return out

    @meshive_tool(server, "connect_storage", title="Connect to Storage", annotations=REVEAL, operation_record=False,
                  arg_docs={
        "storage": STORAGE_ARG_CONFIRM,
        "wait": "Seconds the confirmed call waits for the storage to be ready: 0-90, default 60.",
    })
    async def connect_storage(ctx: Context[Any, Any], storage: str, workspace: str | None = None,
                              wait: float = _CONNECT_WAIT_DEFAULT, confirm: bool = False,
                              operation_id: str | None = None) -> dict[str, Any]:
        """Get an SSH login to a storage volume's files, like the console's Connect, only when the user asks to connect: the `command` to run and a one-time `password` that expires in a few minutes (`expires_at`).
        The volume is reached through an access pod, which the confirmed call starts if there is none, for plain and encrypted storage alike. Encrypted storage is unlocked too; it locks again by itself after `auto_lock_minutes` with no data moving (`remaining_seconds` left) and stays unlocked while a running pod uses it. Plain storage has these two when its access pod closes once no data moves: they are then about that close, not a lock.
        With confirm=false (default) it only returns the storage's connection state and changes nothing (`phase` preparing can also mean that no access pod has been asked for); call again with confirm=true after the user agreed. It needs a read & write key.
        The confirmed call waits up to `wait` seconds (0-90, default 60) for the storage to be ready; if it isn't yet, the result has no password and says to call again.
        Give the command and password to the user and nobody else: never run the command yourself or put the password in files, commits or other tools. Each confirmed call issues a new password."""
        async with meshive_client(ctx) as client:
            ws = await resolve(client, workspace)
            if needs_input(ws):
                return ws
            storage = await resolve_storage(client, ws, storage, confirm=confirm)
            if not confirm:
                current = await call(client.get_storage, storage, ws)
                state = await call(client.get_storage_connection, storage, ws)
                label = current.user_alias or storage
                if state.encrypted:
                    question = (f"Unlock encrypted storage '{label}' and start an access pod for SSH? It locks again "
                                "by itself" + (f" after {state.auto_lock_minutes} minutes." if state.auto_lock_minutes
                                               else " after a while."))
                else:
                    question = f"Open an SSH login to the files on storage '{label}'?"
                return _storage_preview("connect_storage", storage, {"storage": storage, "workspace": ws, "connection": to_dict(state)},
                               question + " The answer includes a one-time SSH password, which is a secret for you "
                                          "alone.")
            seconds = min(max(float(wait), 0.0), _CONNECT_WAIT_MAX)
            try:
                conn = await call(client.connect_storage, storage, ws,
                                  **({"wait": True, "timeout": seconds} if seconds > 0 else {"wait": False}))
            except ToolError as exc:
                # The server keeps preparing the storage after the SDK stops waiting; report where it is.
                if json.loads(str(exc)).get("code") != "wait_timeout":
                    raise
                conn = await call(client.get_storage_connection, storage, ws)
        out = to_dict(conn)
        ssh = getattr(conn, "ssh", None)
        phase = (conn.phase or "").lower()
        if ssh is not None and phase == "ready":
            # web_url carries the password in the URL — don't leave one more copy in the conversation history.
            out.update(command=ssh.command, password=ssh.password,
                       expires_at=ssh.expires_at.isoformat() if ssh.expires_at else None, note=_SSH_NOTE)
            out["next_step"] = ("Give the command and password to the user. " + getattr(conn, "files_note", "") +
                                (f" The storage locks again by itself after {conn.auto_lock_minutes} minutes."
                                 if conn.encrypted and conn.auto_lock_minutes else ""))
        elif phase == "error":
            why = getattr(conn, "message", None)
            out["next_step"] = (f"Nothing was opened. Tell the user why: {why} Don't retry before that is over." if why else
                                "Preparing the storage for SSH failed. Tell the user; they can try again later or check "
                                "the storage in the console. Don't retry on your own.")
        else:
            out["next_step"] = (f"The storage is still being prepared ({conn.phase}). Call connect_storage again with "
                                "confirm=true in about 30 seconds to get the SSH login.")
        return out

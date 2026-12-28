"""The scratch disk at a template's workspace folder: short warnings in the pod previews, only when they apply, and
the error for a create no machine has disk for."""
import dataclasses
import json

import pytest
from meshive.exceptions import ConflictError, MeshiveAPIError
from meshive.models import Pod

from meshive_mcp.serialize import to_dict

pytestmark = pytest.mark.anyio
# The warnings work with any SDK (they are read from the server's answer); the scratch disk fields need one that
# reads them.
needs_scratch_fields = pytest.mark.skipif("scratch_disks" not in {f.name for f in dataclasses.fields(Pod)},
                                          reason="the installed meshive SDK doesn't read scratch disks yet")

WS = "0123456789abcdef"
POD = "0123456789abcdef-3"
SCRATCH = [{"path": "/workspace", "sizeGib": 20.4, "pricePerHour": "0.00208"}]
DELETES = {"code": "deletes_scratch_disk", "message": "Deletes the scratch disk at /workspace and its files."}
SPOT = {"code": "spot_scratch_erased", "message": "Spot: the scratch disk at /workspace is erased if the pod is reclaimed."}
HIDES = {"code": "hides_files", "message": "Files at /workspace/data on the scratch disk are hidden, not deleted."}
MOVE = {"code": "move_deletes_scratch_disk", "message": "Moving this pod deletes its scratch disk at /workspace and its files."}
CONSENT = " Obtain separate explicit consent and pass allow_data_loss=true."


def _payload(result):
    return json.loads(result.content[0].text)


def _setup(**attrs):
    return lambda inst: [setattr(inst, k, v) for k, v in attrs.items()]


# --- create_pod / estimate_pod ---------------------------------------------------------------------------------

@needs_scratch_fields
async def test_create_preview_carries_the_servers_warning_once(mcp_client, fake, with_key):
    fake["setup"] = _setup(estimate_warnings=[SPOT], estimate_scratch_disk={
        "paths": ["/workspace"], "newPaths": ["/workspace"], "initialGb": 20, "pricePerHourUsd": "0.00208"})
    prev = _payload(await mcp_client.call_tool("create_pod", {"name": "p", "template_id": 457, "rental_type": "spot"}))
    assert prev["warnings"] == [SPOT]
    assert "warnings" not in prev["estimate"]                    # one list to show, at the top
    assert SPOT["message"] in prev["question"]
    # The scratch disk's amount is a number where prices already are, with the console's rounding.
    assert prev["estimate"]["scratch_disk"]["price_per_hour_display"] == "$0.002"
    assert prev["estimate"]["scratch_disk"]["new_paths"] == ["/workspace"]


KEPT = {"paths": ["/workspace"], "newPaths": [], "initialGb": 20, "pricePerHourUsd": "0"}


@needs_scratch_fields
@pytest.mark.parametrize("args", [{"pod": POD, "env": {"A": "1"}}, {"pod": POD, "name": "renamed"}])
async def test_update_preview_shows_no_zero_price_for_a_disk_the_pod_keeps(mcp_client, fake, with_key, args):
    """price_per_hour covers only new disks, so a kept disk would read as "$0.000": it is left out, like breakdown."""
    fake["setup"] = _setup(estimate_scratch_disk=KEPT)
    disk = _payload(await mcp_client.call_tool("update_pod", args))["estimate"]["scratch_disk"]
    assert disk == {"paths": ["/workspace"], "new_paths": [], "initial_gb": 20}


@needs_scratch_fields
async def test_update_preview_shows_what_the_kept_disk_costs_when_the_server_says(mcp_client, fake, with_key):
    fake["setup"] = _setup(estimate_scratch_disk={**KEPT, "totalPricePerHourUsd": "0.00208333"})
    prev = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "env": {"A": "1"}}))
    disk = prev["estimate"]["scratch_disk"]
    assert disk["total_price_per_hour"] == "0.00208333" and disk["total_price_per_hour_display"] == "$0.002"
    assert "price_per_hour" not in disk and "price_per_hour_display" not in disk


async def test_previews_without_warnings_have_no_warnings_key(mcp_client, fake, with_key):
    prev = _payload(await mcp_client.call_tool("create_pod", {"name": "p", "template_id": 457}))
    assert "warnings" not in prev and "warnings" not in prev["estimate"]
    est = _payload(await mcp_client.call_tool("estimate_pod", {"name": "p", "template_id": 457}))
    assert "warnings" not in est
    edit = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 2}))
    assert "warnings" not in edit and "scratch disk" not in edit["question"]


async def test_estimate_pod_shows_the_warning_with_the_price(mcp_client, fake, with_key):
    fake["setup"] = _setup(estimate_warnings=[SPOT])
    est = _payload(await mcp_client.call_tool("estimate_pod", {"name": "p", "template_id": 457, "rental_type": "spot"}))
    assert est["warnings"] == [SPOT]
    # next_step points at the list instead of splicing the warning between instructions to the agent.
    assert est["next_step"].startswith("Show the price per hour, hardware and each warnings message to the user.")
    assert SPOT["message"] not in est["next_step"]


# --- update_pod -----------------------------------------------------------------------------------------------

async def test_update_preview_lists_the_servers_warnings_most_severe_first(mcp_client, fake, with_key):
    fake["setup"] = _setup(estimate_warnings=[HIDES, SPOT, DELETES])
    prev = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 2}))
    assert prev["warnings"] == [DELETES, SPOT, HIDES]
    assert prev["question"].endswith(f" {DELETES['message']} {SPOT['message']} {HIDES['message']}")
    assert prev["requires_data_loss_consent"] is False and prev["data_loss_warning"] == ""


async def test_update_that_may_move_the_pod_names_the_scratch_disk(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    args = {"pod": POD, "gpu_count": 4, "allow_node_migration": True, "confirm": True, "operation_id": "edit-move-0100"}
    blocked = _payload(await mcp_client.call_tool("update_pod", args))
    assert blocked["confirmed"] is False and blocked["requires_data_loss_consent"] is True
    assert blocked["warnings"] == [MOVE] and blocked["data_loss_warning"] == MOVE["message"]
    assert blocked["question"].endswith(f" {MOVE['message']}{CONSENT}")
    assert not [c for c in fake["last"].calls if c[0] == "update_pod"]
    # The consent gate is unchanged: with allow_data_loss the edit goes through.
    done = _payload(await mcp_client.call_tool("update_pod", {**args, "allow_data_loss": True}))
    assert done["accepted"] is True


async def test_a_disk_the_edit_deletes_is_not_warned_about_twice(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=SCRATCH + [{"path": "/workspace/output", "sizeGib": 10}],
                           unpreserved_workspace=True, estimate_warnings=[DELETES])
    prev = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "allow_node_migration": True,
                                                              "gpu_count": 4}))
    moved = {"code": "move_deletes_scratch_disk",
             "message": "Moving this pod deletes its scratch disk at /workspace/output and its files."}
    assert prev["warnings"] == [DELETES, moved]
    assert prev["data_loss_warning"] == moved["message"]
    assert prev["question"].endswith(f" {DELETES['message']} {moved['message']}{CONSENT}")


async def test_a_move_after_an_edit_that_deletes_every_disk_needs_no_data_loss_consent(mcp_client, fake, with_key):
    """The edit itself deletes the only scratch disk (deletes_scratch_disk): the move deletes nothing more, so the
    preview asks for no separate consent and a confirmed call goes through without allow_data_loss."""
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, estimate_warnings=[DELETES])
    args = {"pod": POD, "gpu_count": 4, "allow_node_migration": True}
    prev = _payload(await mcp_client.call_tool("update_pod", args))
    assert prev["warnings"] == [DELETES]
    assert prev["requires_data_loss_consent"] is False and prev["data_loss_warning"] == ""
    assert prev["question"].endswith(f" {DELETES['message']}") and CONSENT not in prev["question"]
    done = _payload(await mcp_client.call_tool("update_pod", {**args, "confirm": True,
                                                              "operation_id": "edit-move-0200"}))
    assert done["accepted"] is True
    sent = [c for c in fake["last"].calls if c[0] == "update_pod"]
    assert sent and sent[-1][2].get("allow_data_loss") is False


async def test_update_without_a_move_has_no_move_warning(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 2}))
    assert "warnings" not in prev and "Moving this pod" not in prev["question"]


async def test_warnings_are_capped_dropping_hidden_files_first(mcp_client, fake, with_key):
    hides = [{"code": "hides_files", "message": f"Files at /workspace/d{i} on the scratch disk are hidden, not deleted."}
             for i in range(4)]
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, estimate_warnings=[SPOT] + hides)
    prev = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "allow_node_migration": True,
                                                              "gpu_count": 4}))
    assert [w["code"] for w in prev["warnings"]] == ["move_deletes_scratch_disk", "spot_scratch_erased",
                                                     "hides_files", "hides_files", "hides_files"]


# --- start_pod ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("placement", ["any_node", "wait_any_node"])
async def test_start_that_moves_the_pod_names_its_scratch_disk(mcp_client, fake, with_key, placement):
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": placement}))
    assert prev["requires_data_loss_consent"] is True
    assert prev["warnings"] == [MOVE] and prev["data_loss_warning"] == MOVE["message"]
    assert prev["question"].endswith(f" {MOVE['message']}{CONSENT}")


@pytest.mark.parametrize("placement", ["any_node", "wait_any_node"])
async def test_start_that_moves_a_pod_with_no_listed_scratch_disk_still_says_what_is_lost(mcp_client, fake, with_key,
                                                                                         placement):
    """The server flags data at risk but lists no scratch disk (an old one waiting for cleanup): the consent question
    still says what the move deletes, without a path."""
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": placement}))
    moved = {"code": "move_deletes_scratch_disk", "message": "Moving this pod deletes its scratch disk and its files."}
    assert prev["requires_data_loss_consent"] is True
    assert prev["warnings"] == [moved] and prev["data_loss_warning"] == moved["message"]
    assert prev["question"].endswith(f" {moved['message']}{CONSENT}")


async def test_long_paths_are_clipped_like_the_servers(mcp_client, fake, with_key):
    path = "/workspace/projects/team-alpha/run"                  # 34 characters
    fake["setup"] = _setup(scratch_disks=[{"path": path}], unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": "any_node"}))
    message = prev["warnings"][0]["message"]
    assert message == "Moving this pod deletes its scratch disk at …ace/projects/team-alpha/run and its files."
    assert len(message) <= 90


async def test_start_without_a_scratch_disk_or_a_move_has_no_warning(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False)
    moving = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": "any_node"}))
    assert "warnings" not in moving and moving["requires_data_loss_consent"] is False
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    staying = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": "same_node"}))
    assert "warnings" not in staying and staying["data_loss_warning"] == ""
    picked = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2"}))
    assert "warnings" not in picked and "scratch disk" not in picked["question"]


@pytest.mark.parametrize("tool,args", [
    ("update_pod", {"pod": POD, "gpu_count": 4}),
    ("update_pod", {"pod": POD, "gpu_count": 4, "allow_node_migration": True}),
    ("start_pod", {"pod": "pod-2"}),
    ("start_pod", {"pod": "pod-2", "placement": "any_node"}),
    ("start_pod", {"pod": "pod-2", "placement": "wait_any_node"}),
])
async def test_previews_of_a_pod_without_a_scratch_disk_never_mention_one(mcp_client, fake, with_key, tool, args):
    """Nothing in the preview — question, warnings, the server's estimate and its note — talks about a scratch disk."""
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False)
    prev = _payload(await mcp_client.call_tool(tool, args))
    assert "scratch disk" not in json.dumps(prev)
    assert prev["requires_data_loss_consent"] in (False, None) and "warnings" not in prev


@pytest.mark.parametrize("tool,args", [
    ("update_pod", {"pod": POD, "gpu_count": 4, "allow_node_migration": True}),
    ("start_pod", {"pod": "pod-2", "placement": "any_node"}),
])
async def test_previews_of_a_move_say_once_that_it_deletes_the_scratch_disk(mcp_client, fake, with_key, tool, args):
    """The question carries the sentence once (the warning); the server's note doesn't repeat it."""
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool(tool, args))
    assert prev["warnings"] == [MOVE]
    assert prev["question"].count("scratch disk") == 1
    assert "scratch disk" not in (prev.get("estimate") or {}).get("note", "")


@needs_scratch_fields
async def test_pod_rows_show_the_scratch_disk_price(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True)
    prev = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2"}))
    assert prev["pod"]["scratch_disks"] == [{"path": "/workspace", "size_gib": 20.4, "price_per_hour": "0.00208",
                                             "price_per_hour_display": "$0.002"}]


# --- errors -------------------------------------------------------------------------------------------------

async def test_create_refused_for_disk_says_what_to_ask(mcp_client, fake, with_key):
    message = "No machine has 20 GiB free for the scratch disk; try again later."
    fake["setup"] = lambda inst: inst.raise_on.update(create_pod=MeshiveAPIError(
        400, message, title="Not Enough Disk", raw={"detail": {"title": "Not Enough Disk", "message": message}}))
    result = await mcp_client.call_tool("create_pod", {"name": "p", "template_id": 457, "confirm": True,
                                                       "operation_id": "create-disk-0001"})
    body = _payload(result)
    assert result.is_error and body["code"] == "not_enough_disk" and body["message"] == message
    assert body["next_step"].startswith("Nothing was created. Show the message to the user")


async def test_data_loss_refusal_passes_the_scratch_disk_paths_on(mcp_client, fake, with_key):
    message = ("Moving this pod deletes its scratch disk at /workspace and its files. Confirm the move with "
               "allow_data_loss.")
    detail = {"title": "Data Loss Consent Required", "message": message, "placement": "any_node",
              "hasUnpreservedWorkspace": True, "scratchDiskPaths": ["/workspace"]}
    fake["setup"] = lambda inst: inst.raise_on.update(start_pod=ConflictError(
        409, message, title=detail["title"], raw={"detail": detail}))
    body = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "confirm": True,
                                                             "operation_id": "start-move-0001"}))
    assert body["code"] == "data_loss_consent_required" and body["message"] == message
    assert body["scratchDiskPaths"] == ["/workspace"] and "the files at `scratchDiskPaths`" in body["next_step"]
    assert "unpreserved" not in body["next_step"]


async def test_watched_folders_says_what_nested_volume_means(mcp_client):
    desc = {t.name: t.description for t in (await mcp_client.list_tools()).tools}["watched_folders"]
    assert "nested_volume = overlaps your volume" in desc


# --- Folder disks: the disks Meshive made for a template's folders (outputs, models…) -------------------------

COMFY = [f"/workspace/ComfyUI/{d}" for d in ("input", "models/loras", "models/vae", "output")]


def _folders(paths, **fields):
    return {"pod_fields": {"folderDisks": paths, **fields}}


@pytest.mark.parametrize("tool,args", [("start_pod", {"pod": "pod-2", "placement": "any_node"}),
                                       ("update_pod", {"pod": POD, "gpu_count": 4, "allow_node_migration": True})])
@pytest.mark.parametrize("scratch,folders,said", [
    (SCRATCH, ["/outputs"], "the files at /outputs."),
    ([], ["/inputs", "/outputs"], "the files at /inputs and /outputs."),
    ([], COMFY, "the files at /workspace/ComfyUI/output and 3 other folders."),
    ([], COMFY[:3], "the files at /workspace/ComfyUI/input, /workspace/ComfyUI/models/loras and /workspace/ComfyUI/models/vae."),
])
async def test_a_move_names_the_folders_it_deletes(mcp_client, fake, with_key, tool, args, scratch, folders, said):
    """A move deletes the template's folder disks too. Consent sent without naming them would delete them unsaid: the
    server asks nothing once allow_data_loss is true."""
    fake["setup"] = _setup(scratch_disks=scratch, unpreserved_workspace=bool(scratch), **_folders(folders))
    blocked = _payload(await mcp_client.call_tool(tool, {**args, "confirm": True, "operation_id": "folder-move-01"}))
    moved = {"code": "move_deletes_folders", "message": f"Moving this pod deletes {said}"}
    assert blocked["confirmed"] is False and blocked["requires_data_loss_consent"] is True
    assert blocked["warnings"] == ([MOVE] if scratch else []) + [moved]
    assert blocked["data_loss_warning"] == " ".join(w["message"] for w in blocked["warnings"])
    assert blocked["folders_deleted"] == folders
    assert blocked["question"].endswith(f" {moved['message']}{CONSENT}")
    assert not [c for c in fake["last"].calls if c[0] == tool]
    done = _payload(await mcp_client.call_tool(tool, {**args, "confirm": True, "operation_id": "folder-move-01",
                                                      "allow_data_loss": True}))
    assert "warnings" not in done and [c for c in fake["last"].calls if c[0] == tool]


async def test_folders_do_not_hide_an_unlisted_scratch_disk(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=True, **_folders(["/outputs"]))
    prev = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": "any_node"}))
    assert [w["message"] for w in prev["warnings"]] == ["Moving this pod deletes its scratch disk and its files.",
                                                        "Moving this pod deletes the files at /outputs."]


async def test_folders_are_not_mentioned_when_the_pod_stays(mcp_client, fake, with_key):
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False, **_folders(["/outputs"]))
    staying = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2", "placement": "same_node"}))
    edited = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 2}))
    # An edit of a stopped pod is only saved: the pod doesn't move, and the server asks for no consent.
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False, **_folders(["/outputs"], status="stopped"))
    stopped = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 4,
                                                                 "allow_node_migration": True}))
    # ... also when the edit itself deletes the stopped pod's only scratch disk.
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, estimate_warnings=[DELETES],
                           **_folders(["/outputs"], status="stopped"))
    saved = _payload(await mcp_client.call_tool("update_pod", {"pod": POD, "gpu_count": 4, "confirm": True,
                                                               "allow_node_migration": True,
                                                               "operation_id": "stopped-edit-01"}))
    assert saved["accepted"] is True
    for answer in (staying, edited, stopped):
        assert "warnings" not in answer and not answer.get("requires_data_loss_consent")


async def test_pods_and_previews_list_the_folder_disks(mcp_client, fake, with_key):
    """A pod with folder disks only has no scratch disk and nothing unpreserved; without its folders the answer reads
    as if a move deleted nothing."""
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False, **_folders(COMFY))
    assert _payload(await mcp_client.call_tool("pods", {"pod": POD}))["pod"]["folder_disks"] == COMFY
    preview = _payload(await mcp_client.call_tool("start_pod", {"pod": "pod-2"}))
    assert preview["pod"]["folder_disks"] == COMFY
    # A server that doesn't send them: no key, because an empty list would say there are none.
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False)
    assert "folder_disks" not in _payload(await mcp_client.call_tool("pods", {"pod": POD}))["pod"]


@pytest.mark.parametrize("parsed,sent,shown", [
    (["/outputs"], ["/outputs"], ["/outputs"]),     # an SDK that reads them
    (None, ["/outputs"], ["/outputs"]),             # one that has the field but was given only the raw answer
    (None, [], []),
    (None, None, None),                             # a server that doesn't send them
])
def test_folder_disks_with_an_sdk_that_has_the_field(parsed, sent, shown):
    newer = dataclasses.make_dataclass("Pod", [("folder_disks", "list[str] | None", None)], bases=(Pod,))
    pod = newer.from_dict({"podName": POD, **({} if sent is None else {"folderDisks": sent})})
    pod.folder_disks = parsed
    assert to_dict(pod).get("folder_disks", None) == shown
    assert ("folder_disks" in to_dict(pod)) is (shown is not None)


@pytest.mark.parametrize("placement", ["any_node", "wait_any_node"])
async def test_a_started_move_names_what_it_deletes(mcp_client, fake, with_key, placement):
    """A confirmed call can come without a preview, so its answer names the paths too."""
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, **_folders(["/outputs"]))
    done = _payload(await mcp_client.call_tool("start_pod", {
        "pod": "pod-2", "placement": placement, "confirm": True, "allow_data_loss": True,
        "operation_id": "started-move-01"}))
    assert done["deleted_if_moved"] == ["/workspace", "/outputs"]
    assert done["next_step"].endswith(" If the pod starts on another machine, the files at the paths in "
                                      "`deleted_if_moved` are deleted; tell the user.")


async def test_an_edit_that_may_move_the_pod_names_what_that_deletes(mcp_client, fake, with_key):
    args = {"pod": POD, "gpu_count": 4, "allow_node_migration": True, "allow_data_loss": True, "confirm": True,
            "operation_id": "edited-move-01"}
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, **_folders(["/outputs"]))
    done = _payload(await mcp_client.call_tool("update_pod", args))
    assert done["deleted_if_moved"] == ["/workspace", "/outputs"]
    assert " If the edit moves the pod to another machine, the files at the paths in `deleted_if_moved` are deleted; " \
           "tell the user." in done["next_step"]
    # A pod that failed isn't restarted by the edit but can move; only a stopped or waiting one stays where it is.
    fake["setup"] = _setup(scratch_disks=[], unpreserved_workspace=False, pod_running=False,
                           **_folders(["/outputs"], status="error"))
    assert _payload(await mcp_client.call_tool("update_pod", args))["deleted_if_moved"] == ["/outputs"]
    # The edit itself deletes the scratch disk, moved or not: only the folders depend on the move.
    fake["setup"] = _setup(scratch_disks=SCRATCH, unpreserved_workspace=True, estimate_warnings=[DELETES],
                           **_folders(["/outputs"]))
    assert _payload(await mcp_client.call_tool("update_pod", args))["deleted_if_moved"] == ["/outputs"]


async def test_nothing_is_said_about_a_move_that_deletes_nothing(mcp_client, fake, with_key):
    both = {"confirm": True, "allow_data_loss": True, "operation_id": "no-move-0001"}
    edit = ("update_pod", {"pod": POD, "gpu_count": 4, "allow_node_migration": True, **both})
    at_risk = {"scratch_disks": SCRATCH, "unpreserved_workspace": True}
    for (tool, args), attrs in [
        (("start_pod", {"pod": "pod-2", "placement": "same_node", **both}), {**at_risk, **_folders(["/outputs"])}),
        (("start_pod", {"pod": "pod-2", "placement": "any_node", **both}),
         {"scratch_disks": [], "unpreserved_workspace": False, **_folders([])}),
        (edit, {"scratch_disks": [], "unpreserved_workspace": False, **_folders([])}),
        # Only saved, or only renamed: the pod doesn't move.
        (edit, {**at_risk, "pod_running": False, **_folders(["/outputs"], status="stopped")}),
        (("update_pod", {"pod": POD, "name": "new", "allow_node_migration": True, **both}),
         {**at_risk, **_folders(["/outputs"])}),
    ]:
        fake["setup"] = _setup(**attrs)
        done = _payload(await mcp_client.call_tool(tool, args))
        assert done["accepted"] is True and "deleted_if_moved" not in done
        assert "another machine" not in done["next_step"]


async def test_descriptions_say_what_a_move_deletes(mcp_client):
    tools = {t.name: t for t in (await mcp_client.list_tools()).tools}
    assert "`folder_disks`" in tools["pods"].description
    for name in ("estimate_pod", "create_pod", "update_pod"):
        assert ("a reclaimed spot pod moves to another machine and loses its scratch disk and template folders"
                in tools[name].input_schema["properties"]["rental_type"]["description"])

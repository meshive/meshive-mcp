"""What the console tells people before and after they act on a pod, a serving, a task or an asset: the tools say it too."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest
from conftest import MACHINE_ID, _machine
from meshive.exceptions import ConflictError, MeshiveAPIError
from meshive.models import (AssetPage, AssetStorage, Credit, Logs, MachineDetail, PodMetrics, Serving, ServingModel,
                            Storage, TaskEstimate, WatchedFolders)
from meshive_mcp.errors import asset_write_error, pod_asset_error, serving_write_error, translate

pytestmark = pytest.mark.anyio

WS = "0123456789abcdef"
DISKS = {"scratchDisks": [{"path": "/workspace", "sizeGib": 4}], "folderDisks": ["/outputs"], "storageRatePerHour": "0.012"}
LOCAL = {"pvName": "1111111111111111", "userAlias": "cache", "capacity": 10240, "storageType": "hostPath", "mountPath": "/cache"}


def _payload(result):
    return json.loads(result.content[0].text)


def _calls(fake, name):
    return [c for c in fake["last"].calls if c[0] == name]


def with_pod(fake, **fields):
    fake["setup"] = lambda inst: setattr(inst, "pod_fields", fields)


async def ask(client, tool, **args):
    return _payload(await client.call_tool(tool, args))


async def test_a_pod_says_what_is_wrong_and_what_it_runs_on(mcp_client, fake, with_key):
    with_pod(fake, machineOffline={"since": None, "emailOnReturn": True}, status="unreachable", machine={"machineId": "m-1"},
             request={"gpu": {"model": "RTX 5090", "number": 1, "vram": 32}, "cpu": {"core": 12}})
    pod = (await ask(mcp_client, "pods", pod="pod-1"))["pod"]
    assert pod["gpu_model"] == "RTX 5090" and pod["vcpu"] == 12 and pod["machine_id"] == "m-1"
    assert pod["status_notes"][0].startswith("Its machine is disconnected. Restarting doesn't help")
    assert "disk_move" not in pod and "uploader" not in pod and "min_cuda" not in pod      # nothing to say: no null


async def test_what_a_pod_runs_is_shown_for_one_pod_without_values(mcp_client, fake, with_key):
    template = {"image": "org/app:1", "command": ["/bin/sh", "-c", "exec run"], "args": [], "envs": [
        {"key": "TOKEN", "value": "hunter2", "isSecret": True}, {"key": "MODE", "value": "plain-value"}]}
    with_pod(fake, template=template)
    pod = (await ask(mcp_client, "pods", pod="pod-1"))["pod"]
    assert (pod["image"], pod["command"], pod["args"]) == ("org/app:1", ["/bin/sh", "-c", "exec run"], [])
    assert pod["envs"] == [{"key": "TOKEN", "secret": True, "from_template": False},
                           {"key": "MODE", "secret": False, "from_template": False}]
    assert "hunter2" not in str(pod) and "plain-value" not in str(pod)
    preview = await ask(mcp_client, "delete_pod", pod="pod-1")
    assert not {"image", "command", "args", "envs"} & set(preview["pod"])


async def test_pod_metrics_warn_about_a_full_system_disk(mcp_client, fake, with_key):
    def setup(inst):
        async def get_pod_metrics(pod, ws):
            return PodMetrics.from_dict({"podName": pod, "ephemeralStorage": {"request": 51200, "usage": 48000}})
        inst.get_pod_metrics = get_pod_metrics
    fake["setup"] = setup
    pod = (await ask(mcp_client, "pods", pod="pod-1", include_metrics=True))["pod"]
    assert "At 50 GiB the pod restarts" in pod["metrics"]["system_disk_warning"]


@pytest.mark.parametrize("tool, verb", [("stop_pod", "Stopping"), ("restart_pod", "Restarting")])
async def test_stop_and_restart_tell_what_they_erase(mcp_client, fake, with_key, tool, verb):
    with_pod(fake, **DISKS)
    step = (await ask(mcp_client, tool, pod="pod-1", operation_id="test-operation-0001"))["next_step"]
    assert f"Tell the user: {verb} erases the files outside /outputs and /workspace" in step
    assert ("$0.012/hour" in step) is (tool == "stop_pod")


async def test_delete_preview_says_what_is_lost_and_what_is_not_uploaded(mcp_client, fake, with_key):
    def setup(inst):
        inst.pod_fields = {**DISKS, "linkedStorages": [LOCAL]}

        async def get_watched_folders(pod, ws):
            return WatchedFolders.from_dict({"version": "1:a", "roots": [{"path": "/outputs", "origin": "template"}],
                                             "status": {"agent": "2.2", "roots": [{"path": "/outputs", "pending": 12}]}})
        inst.get_watched_folders = get_watched_folders
    fake["setup"] = setup
    question = (await ask(mcp_client, "delete_pod", pod="pod-1"))["question"]
    for said in ("the ones at /outputs and /workspace included", "12 files in its saved folders are not uploaded",
                 "Stopping it instead keeps its disks", "Its local volume 'cache' (10 GiB) is kept and stays billed"):
        assert said in question, question


async def test_delete_preview_survives_folders_that_cannot_be_read(mcp_client, fake, with_key):
    def setup(inst):
        async def get_watched_folders(pod, ws):
            raise MeshiveAPIError(500, "boom")
        inst.get_watched_folders = get_watched_folders
    fake["setup"] = setup
    assert "This erases every file" in (await ask(mcp_client, "delete_pod", pod="pod-1"))["question"]


async def test_start_preview_offers_the_way_that_keeps_the_files(mcp_client, fake, with_key):
    with_pod(fake, **DISKS, status="stopped", linkedStorages=[LOCAL], originalNodeRemovedAt="2027-01-03T04:00:00Z")
    moving = (await ask(mcp_client, "start_pod", pod="pod-1", placement="any_node"))["question"]
    assert "choose Move everything" in moving and "the pod can't use it from another one, and it stays billed" in moving
    waiting = (await ask(mcp_client, "start_pod", pod="pod-1", placement="wait_same_node"))["question"]
    assert "deleted at 2027-01-03 04:00 UTC" in waiting and "waiting for the machine loses them" in waiting
    assert "Move everything" not in waiting


async def test_a_pod_moving_with_its_disks_is_not_offered_a_start(mcp_client, fake, with_key):
    with_pod(fake, status="stopped", diskMove={"state": "copying", "percent": 40, "diskRatePerHour": "0.02"})
    pod = (await ask(mcp_client, "pods", pod="pod-1"))["pod"]
    assert pod["disk_move"]["percent"] == 40 and pod["disk_move"]["disk_rate_per_hour_display"] == "$0.020"
    access = await ask(mcp_client, "ssh_access", pod="pod-1")
    assert access["command"] is None and "can't be started" in access["next_step"] and not _calls(fake, "ssh_access")


async def test_previous_run_says_why_it_has_no_lines(mcp_client, fake, with_key):
    def setup(inst):
        async def get_pod_logs(pod, ws, **kw):
            return Logs.from_dict({"podName": pod, "workspace": ws, "source": "none", "count": 0, "lines": [],
                                   "previous": {"summary": "It ended.", "unavailable": True, "logState": "empty"}})
        inst.get_pod_logs = get_pod_logs
    fake["setup"] = setup
    previous = (await ask(mcp_client, "logs", pod="pod-1"))["previous"]
    assert previous["log_state"] == "empty" and previous["text"] is None


# --- servings ---

NO_GPU = {"overall": False, "suggestedCapPerHour": "0.5", "gpuCandidates": [
    {"gpuLabel": "RTX 5090", "pricePerHour": "0.6", "available": False, "compatible": True}]}
WRONG_FORMAT = {"overall": False, "gpuCandidates": [
    {"gpuLabel": "RTX 5090", "available": False, "compatible": False, "incompatibleReason": "FP8 isn't supported on it."}]}
DEPLOY = {"model_registration_id": 12, "price_cap_per_hour": 0.4, "workspace": WS}


async def test_deploy_preview_says_the_cap_covers_gpu_time_only(mcp_client, fake, with_key):
    body = await ask(mcp_client, "deploy_serving", **DEPLOY)
    assert "of GPU time each" in body["question"] and "Model storage is billed on top" in body["question"]
    assert "also if it then fails to start" in body["question"] and body["max_hourly_cost_covers"].startswith("GPU time only")


@pytest.mark.parametrize("availability, said", [
    (NO_GPU, "the deploy would be refused: choose a higher cap or try later."),
    (WRONG_FORMAT, "Waiting or a higher cap won't help; use another quantization")])
async def test_deploy_preview_says_it_would_be_refused(mcp_client, fake, with_key, availability, said):
    fake["setup"] = lambda inst: setattr(inst, "availability", availability)
    question = (await ask(mcp_client, "deploy_serving", **DEPLOY))["question"]
    assert said in question and "until one is" not in question


@pytest.mark.parametrize("current_cap", ["0.01", "0.9"], ids=["raised: asked first", "lowered: applied at once"])
async def test_scale_to_a_cap_no_gpu_fits_says_new_replicas_wait(mcp_client, fake, with_key, current_cap):
    def setup(inst):
        inst.availability = NO_GPU

        async def get_serving(sid):
            return Serving.from_dict({"id": 7, "namespaceName": WS, "registrationId": 12, "status": "active", "minReplicas": 1,
                                      "maxReplicas": 3, "priceCapPerHour": current_cap, "currentReplicas": 1})
        inst.get_serving = get_serving
    fake["setup"] = setup
    body = await ask(mcp_client, "scale_serving", serving=7, price_cap_per_hour=0.05, operation_id="test-operation-0002")
    assert "new replicas wait until one is" in body["question" if current_cap == "0.01" else "next_step"]


@pytest.mark.parametrize("modality, default_bucket, said", [
    ("image", None, ["about 10 days"]), ("video", 3, ["about 10 days", "pass output_bucket=3"]), ("text", 3, [])])
async def test_deploy_preview_says_where_outputs_go(mcp_client, fake, with_key, modality, default_bucket, said):
    def setup(inst):
        async def list_models(ws):
            return [ServingModel.from_dict({"id": 12, "displayName": "m", "modality": modality})]

        async def get_asset_storage_setting(ws):
            return type("Setting", (), {"credential_id": default_bucket, "label": "renders"})()
        inst.list_models, inst.get_asset_storage_setting = list_models, get_asset_storage_setting
    fake["setup"] = setup
    question = (await ask(mcp_client, "deploy_serving", **DEPLOY))["question"]
    assert all(text in question for text in said) and ("10 days" in question) is bool(said)


# --- tasks, assets, account, machines ---

@pytest.mark.parametrize("estimate, said", [
    ({"resources": {"estimated_runtime_compute_cost_usd": "1.38"}}, "about $1.38 of compute if it runs the whole 7200s"),
    ({"resources": {"estimated_runtime_compute_cost_usd": "1.38"}, "diskPricePerHourUsd": "0.00312"},
     "if it runs the whole 7200s, plus $0.003/hour for its disks?"),
    ({"resources": {}}, "an amount that depends on the machine for at most 7200s")])
async def test_submit_preview_says_what_the_full_run_costs(mcp_client, fake, with_key, estimate, said):
    def setup(inst):
        async def estimate_task(name, script, **kw):
            return TaskEstimate.from_dict({"maxDurationS": 7200, **estimate})
        inst.estimate_task = estimate_task
    fake["setup"] = setup
    body = await ask(mcp_client, "submit_task", name="t", script="x", image="i", cpu_preset="micro-2c8g", max_duration=7200,
                     workspace=WS)
    assert said in body["question"]


@pytest.mark.parametrize("state, said", [("normal", None), ("grace", "will be blocked at 2027-01-05 00:00 UTC"),
                                         ("blocked", "Uploading and using assets is blocked")])
async def test_assets_list_says_when_unpaid_assets_go(mcp_client, fake, with_key, state, said):
    def setup(inst):
        async def get_asset_storage(ws):
            return AssetStorage.from_dict({"creditState": state, "blocksAt": "2027-01-05T00:00:00Z",
                                           "purgeDeadlineAt": "2027-01-19T00:00:00Z"})

        async def list_assets(ws, **kw):
            return AssetPage.from_dict({"items": [], "total": 0})
        inst.get_asset_storage, inst.list_assets = get_asset_storage, list_assets
    fake["setup"] = setup
    note = (await ask(mcp_client, "assets", workspace=WS)).get("note") or ""
    assert (said is None and "credit ran out" not in note) or (said in note and "deleted for good at 2027-01-19" in note)


async def test_account_shows_when_a_depleted_accounts_resources_go(mcp_client, fake, with_key):
    def setup(inst):
        async def get_credit():
            return Credit.from_dict({"creditBalance": -0.5, "deletionScheduledAt": "2027-01-08T00:00:00Z"})
        inst.get_credit = get_credit
    fake["setup"] = setup
    assert (await ask(mcp_client, "account"))["credit"]["deletion_scheduled_at"].startswith("2027-01-08")
    fake.pop("setup")
    assert "deletion_scheduled_at" not in (await ask(mcp_client, "account"))["credit"]


async def test_a_full_machine_disk_says_what_must_not_be_deleted(mcp_client, fake, with_key):
    issue = {"kind": "full", "device": "/", "value": 92, "topPaths": [{"path": "/var/lib/containerd", "bytes": 9}]}

    def setup(inst):
        async def get_machine(mid):
            return MachineDetail.from_dict({**_machine(mid, "box"), "diskWarnings": [issue], "diskHealth": {"issues": [issue]}})

        async def get_machine_metrics(mid):
            raise MeshiveAPIError(400, "This machine is offline.", title="No Metrics Available")
        inst.get_machine, inst.get_machine_metrics = get_machine, get_machine_metrics
    fake["setup"] = setup
    body = await ask(mcp_client, "machines", machine=MACHINE_ID, include_metrics=True)
    assert "Never delete anything under /var/lib/containerd" in body["note"]
    assert body["machine"]["disk_warnings"][0]["largest_folders"] == [{"path": "/var/lib/containerd", "bytes": 9}]
    assert body["machine"]["metrics"] is None and body["machine"]["metrics_error"] == "This machine is offline."


# --- refusals: the next step has to fit the reason ---

def read(reader, status, title, message="m", code=None):
    cls = ConflictError if status == 409 else MeshiveAPIError
    return json.loads(str(reader(cls(status, message, title=title, raw={"detail": {"title": title, "code": code}}))))


@pytest.mark.parametrize("status, title, code, said", [
    (400, "No Available Node", "no_capacity", "Nothing was submitted and nothing is billed"),
    (409, "Storage Offline", "storage_offline", "restarting or recreating the pod doesn't help"),
    (409, "Storage update in progress", "storage_update", "up to about 3 hours"),
    (409, "Pod Is Moving", "disk_moving", "Wait until the move ends"),
    (409, "Storage Is Moving", "disk_moving", "Wait until the move ends"),
    (409, "Freeze In Progress", "freeze_in_progress", "Wait until that ends"),
    (409, "Local Storage Stays Behind", "local_storage_stays_behind", "Move everything"),
    (409, "Pod Starting", "pod_starting", "The command was not run"),
    (409, "Pod Unreachable", "pod_unreachable", "restarting doesn't help"),
    (409, "Pod Not Running", "pod_not_running", "start_pod"),
    (409, "Connection limit reached", "connection_limit", "an hour without activity"),
    (409, "Operation in progress", "operation_in_progress", "stop_pod"),
    (409, "Maintenance Not Available", "maintenance_not_available", "up to about 3 hours"),
    (400, "SSH Password Generation Failed", "pod_not_ready", "shows it `running`"),
    (400, "Input asset is not ready", "asset_not_ready", "`upload_status`"),
    (400, "Reference asset not supported", "asset_not_placeable", "import_asset"),
    (400, "Asset Usage Blocked", "asset_usage_blocked", "add credit"),
    (400, "Storage Limit Reached", "storage_limit_reached", "delete assets"),
    (400, "Personal can't be renamed", "personal_workspace", "create_workspace"),
    (400, "Personal is yours alone", "personal_workspace", "create_workspace")])
def test_refusals_say_what_fits_the_reason(status, title, code, said):
    body = read(translate, status, title)
    assert body["code"] == code and said in body["next_step"]
    assert "Fix the arguments" not in body["next_step"] and "matching list tool" not in body["next_step"]


@pytest.mark.parametrize("message, code, said", [
    ("No billing user found for workspace", "no_billing_owner", "under Team"),
    ("Pause available only for ACTIVE deployments (current: provisioning)", "serving_not_active", "delete_serving")])
def test_untitled_refusals_are_told_apart_by_their_message(message, code, said):
    body = read(translate, 400, "Error", message)
    assert body["code"] == code and said in body["next_step"] and body["message"] == message


@pytest.mark.parametrize("reader, status, title, code, said", [
    (serving_write_error, 400, "No GPU within your price cap", "price_exceeds_cap", "don't raise it on your own"),
    (serving_write_error, 400, "No appropriate node available", "no_capacity", "a higher price cap doesn't help"),
    (serving_write_error, 400, "No GPU Available", "no_capacity", "a higher price cap doesn't help"),
    (asset_write_error, 409, "Asset In Use", "asset_in_use", "remove_pod_asset"),
    (asset_write_error, 400, "Storage Credential Error", "bucket_access_failed", "Storage › Buckets"),
    (pod_asset_error, 409, "Asset Not Ready", "asset_not_ready", "`stale`"),
    (pod_asset_error, 403, "Asset Not Available", "asset_unavailable", "source_missing"),
    (pod_asset_error, 400, "Source Token Missing", "source_token_missing", "Saving a new token isn't enough")])
def test_tool_refusals_say_what_fits_the_reason(reader, status, title, code, said):
    body = read(reader, status, title)
    assert body["code"] == code and said in body["next_step"]


TASK = {"externalId": "task_1", "name": "t", "namespaceName": WS, "status": "pulling", "pricePerHour": "1", "totalCost": "0"}


async def task(client, fake, **over):
    fake["setup"] = lambda inst: inst.tasks.append({**TASK, **over})
    return (await ask(client, "tasks", task="task_1"))["task"]


async def test_a_task_that_cannot_start_says_so_in_tasks(mcp_client, fake, with_key):
    stuck = await task(mcp_client, fake, startProgress={"stage": "downloading_image", "problem": "image_not_found",
                                                        "freeUntilStart": True})
    assert stuck["start_progress"]["problem"] == "image_not_found" and "start_by" not in stuck["start_progress"]
    assert "Waiting doesn't help: stop the task" in stuck["start_progress"]["message"]
    assert not {"stopping", "refund_note", "billing_settled_at"} & set(stuck)


async def test_a_task_shutting_down_refunded_or_filtered_says_so(mcp_client, fake, with_key):
    assert (await task(mcp_client, fake, status="running", weInitiatedDelete=True))["stopping"] is True
    failed = await task(mcp_client, fake, status="failed", faultClass="platform")
    assert "all of its compute cost is refunded" in failed["refund_note"] and "start_progress" not in failed
    empty = await task(mcp_client, fake, status="succeeded", outputs={"phase": "empty"}, outputInclude=["*.png"])
    assert empty["outputs"]["summary"].startswith("No output files were saved: only files matching the output filter (*.png)")
    over = {"phase": "partially_saved", "filesSaved": 2000, "filesNotSaved": 9, "filesOverLimit": 9, "filesLimit": 2000}
    assert "The files closest to /outputs were kept" in (await task(mcp_client, fake, status="succeeded", outputs=over))["outputs"]["summary"]
    saving = await task(mcp_client, fake, status="succeeded", usesEphemeralLv=True, outputs={"phase": "preparing"})
    assert saving["outputs"]["summary"].endswith("the task's disks are until saving finishes.")


async def test_pods_say_what_a_stop_did_not_keep_and_what_nobody_checks(mcp_client, fake, with_key):
    with_pod(fake, status="stopped", unkeptFolders=[{"path": "/a", "reason": "no_room"}],
             template={"endpoints": [{"userAlias": "db", "containerPort": 5432, "readinessState": "preparing", "isExternal": False}]})
    pod = (await ask(mcp_client, "pods", pod="pod-1"))["pod"]
    assert any("didn't keep the files (not enough disk space) in /a" in note for note in pod["status_notes"])
    assert "unkept_folders" not in pod and pod["endpoints"][0]["readiness"] == "unchecked"


@pytest.mark.parametrize("status, said", [("waiting", "starts by itself with the new settings: don't call start_pod"),
                                          ("stopped", "at its next start (start_pod)")])
async def test_an_edit_of_a_waiting_pod_needs_no_start(mcp_client, fake, with_key, status, said):
    def setup(inst):
        inst.pod_fields = {"status": status}
        estimate = inst._pod_update_estimate
        inst._pod_update_estimate = lambda *a, **kw: replace(estimate(*a, **kw), restarts=False)
    fake["setup"] = setup
    done = await ask(mcp_client, "update_pod", pod="pod-1", vcpu=8, confirm=True, operation_id="test-operation-0001")
    assert said in done["next_step"]


async def test_connect_storage_says_where_the_files_are_and_why_it_failed(mcp_client, fake, with_key):
    def setup(inst, **fields):
        connection = inst._connection
        inst._connection = lambda *a, **kw: replace(connection(*a, **kw), **fields)
    args = {"storage": "pv-1", "confirm": True, "operation_id": "test-operation-0001"}
    fake["setup"] = lambda inst: setup(inst, mount_path="/mnt/data")
    assert "The volume is at /mnt/data. Save files there" in (await ask(mcp_client, "connect_storage", **args))["next_step"]
    fake["setup"] = lambda inst: setup(inst, phase="error", ssh=None, code="storage_update", message="Meshive is updating it.")
    failed = await ask(mcp_client, "connect_storage", **args)
    assert failed["next_step"] == "Nothing was opened. Tell the user why: Meshive is updating it. Don't retry before that is over."


async def test_storages_show_an_update_and_a_connection_about_to_restart(mcp_client, fake, with_key):
    async def get_storage(pv, ws):
        return Storage.from_dict({"pvName": pv, "isPlatformUpdate": True, "connectUsage": {
            "outsideVolume": {"usedBytes": 9 * 1024 ** 3, "limitBytes": 10 * 1024 ** 3}}})
    fake["setup"] = lambda inst: setattr(inst, "get_storage", get_storage)
    shown = (await ask(mcp_client, "storages", storage="pv-1"))["storage"]
    assert shown["is_platform_update"] is True and "At the limit it restarts" in shown["access_warning"]

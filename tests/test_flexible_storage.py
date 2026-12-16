"""Flexible storage size in create_storage, update_storage and a pod's local_volumes: arguments, previews, errors."""
import json

import pytest
from conftest import FakeMeshive
from meshive.exceptions import MeshiveAPIError

pytestmark = pytest.mark.anyio

WS = "0123456789abcdef"


def _payload(result):
    return json.loads(result.content[0].text)


def _calls(fake, name):
    return [c for c in fake["last"].calls if c[0] == name]


def _api(status, title, message="m", **detail):
    return MeshiveAPIError(status, message, title=title, raw={"detail": {"title": title, "message": message, **detail}})


async def test_create_flexible_storage_preview_then_create(mcp_client, fake, with_key):
    args = {"name": "grow", "size_mode": "Flexible", "max_size_gb": 200}
    prev = _payload(await mcp_client.call_tool("create_storage", args))
    q = prev["question"]
    assert q.startswith("Create flexible network (nfs) storage 'grow'")
    assert "growing as it fills up to 200 GiB" in q and "/hour to start (billed at its current size)" in q
    assert "It emails the user if it can't grow." in q and "usage warning" not in q
    assert "grows as it fills" in prev["note"]
    (_, a, kw), = _calls(fake, "estimate_storage")
    assert a == ("grow", None) and kw["size_mode"] == "flexible" and kw["max_size_gb"] == 200
    assert "usage_warning" not in kw            # left to the server's default

    await mcp_client.call_tool("create_storage", {**args, "confirm": True, "operation_id": prev["operation_id"]})
    (_, a, kw), = _calls(fake, "create_storage")
    assert a == ("grow", None) and kw["size_mode"] == "flexible" and kw["max_size_gb"] == 200


async def test_create_fixed_storage_sends_nothing_new(mcp_client, fake, with_key):
    prev = _payload(await mcp_client.call_tool("create_storage", {"name": "data", "size_gb": 20}))
    assert prev["question"].startswith("Create 20 GiB network (nfs) storage 'data'")
    assert "A usage warning is sent when it is 90% full." in prev["question"] and "note" not in prev
    (_, a, kw), = _calls(fake, "estimate_storage")
    assert a == ("data", 20) and not {"size_mode", "max_size_gb", "usage_warning"} & kw.keys()
    off = _payload(await mcp_client.call_tool("create_storage", {"name": "data", "size_gb": 20,
                                                                 "usage_warning": False}))
    assert "usage warning" not in off["question"]
    assert _calls(fake, "estimate_storage")[0][2]["usage_warning"] is False


@pytest.mark.parametrize("args, words", [
    ({"size_mode": "flexible", "size_gb": 20}, "can't be set"),
    ({}, "is required"),
    ({"size_gb": 20, "max_size_gb": 40}, "only when"),
    ({"size_gb": 20, "size_mode": "elastic"}, '"fixed" or "flexible"'),
])
async def test_create_storage_argument_errors(mcp_client, fake, with_key, args, words):
    result = await mcp_client.call_tool("create_storage", {"name": "grow", **args})
    body = _payload(result)
    assert result.is_error and body["code"] == "invalid_argument" and words in body["message"]
    assert "last" not in fake or not _calls(fake, "estimate_storage")


async def test_update_storage_to_flexible_and_back(mcp_client, fake, with_key):
    prev = _payload(await mcp_client.call_tool("update_storage", {"storage": "pv-1", "size_mode": "flexible",
                                                                  "max_size_gb": 300}))
    assert "let it grow as it fills up to 300 GiB (billed at its current size)" in prev["question"]
    assert _calls(fake, "estimate_storage_update")[0][2] == {"size_mode": "flexible", "max_size_gb": 300}

    fixed = _payload(await mcp_client.call_tool("update_storage", {"storage": "pv-1", "size_mode": "fixed"}))
    assert "stop it growing and keep its current size" in fixed["question"]
    assert _calls(fake, "estimate_storage_update")[0][2] == {"size_mode": "fixed"}


async def test_update_storage_max_size(mcp_client, fake, with_key):
    prev = _payload(await mcp_client.call_tool("update_storage", {"storage": "pv-1", "no_max_size": True}))
    assert "let it grow with no max size" in prev["question"]
    assert _calls(fake, "estimate_storage_update")[0][2] == {"max_size_gb": None}      # null: no max size
    await mcp_client.call_tool("update_storage", {"storage": "pv-1", "no_max_size": True, "confirm": True,
                                                  "operation_id": prev["operation_id"]})
    (_, _, kw), = _calls(fake, "update_storage")
    assert kw["max_size_gb"] is None and "size_mode" not in kw

    raised = _payload(await mcp_client.call_tool("update_storage", {"storage": "pv-1", "max_size_gb": 500}))
    assert "let it grow up to 500 GiB" in raised["question"]


@pytest.mark.parametrize("args", [
    {"max_size_gb": 100, "no_max_size": True},
    {"size_mode": "fixed", "max_size_gb": 100},
    {"size_mode": "fixed", "no_max_size": True},
])
async def test_update_storage_argument_errors(mcp_client, fake, with_key, args):
    result = await mcp_client.call_tool("update_storage", {"storage": "pv-1", **args})
    assert result.is_error and _payload(result)["code"] == "invalid_argument"
    assert "last" not in fake or not _calls(fake, "estimate_storage_update")


@pytest.mark.parametrize("title, code", [
    ("Flexible Size Not Available", "flexible_size_unavailable"),
    ("Flexible Storage Grows By Itself", "flexible_size_set"),
    ("Invalid Max Size", "invalid_max_size"),
    ("Max Size Needs Flexible", "max_size_needs_flexible"),
])
async def test_server_refusals_have_codes(mcp_client, fake, with_key, title, code):
    fake["setup"] = lambda inst: inst.raise_on.update(estimate_storage_update=_api(400, title, currentSizeGb=14))
    body = _payload(await mcp_client.call_tool("update_storage", {"storage": "pv-1", "size_gb": 30}))
    assert body["code"] == code and body["next_step"]


async def test_older_sdk_says_flexible_is_unavailable(mcp_client, fake, with_key, monkeypatch):
    # The signatures of an SDK from before flexible storage: no size_mode, and no **kwargs
    async def old_create_storage(self, name, size_gb, *, workspace=None, storage_type="nfs", disk_type="NVMe",
                                 encrypted=False, region=None, max_price_per_hour=None, idempotency_key=None,
                                 usage_warning=None, usage_warning_threshold=None):
        raise AssertionError("not called")

    async def old_update_storage(self, pv, ws, *, name=None, size_gb=None, usage_warning=None,
                                 usage_warning_threshold=None, idempotency_key=None):
        raise AssertionError("not called")

    monkeypatch.setattr(FakeMeshive, "create_storage", old_create_storage)
    monkeypatch.setattr(FakeMeshive, "update_storage", old_update_storage)
    for tool, args in (("create_storage", {"name": "grow", "size_mode": "flexible"}),
                       ("update_storage", {"storage": "pv-1", "no_max_size": True})):
        result = await mcp_client.call_tool(tool, args)
        assert result.is_error and _payload(result)["code"] == "flexible_size_unavailable"
    # a fixed size still works
    assert not (await mcp_client.call_tool("create_storage", {"name": "data", "size_gb": 20})).is_error


async def test_local_volumes_pass_flexible_through(mcp_client, fake, with_key):
    volumes = [{"name": "scratch", "mount_path": "/scratch", "size_mode": "flexible", "max_size_gb": 100,
                "delete_with_pod": True}]
    await mcp_client.call_tool("estimate_pod", {"name": "p", "template_id": 457, "gpu_model": "RTX 3060",
                                                "local_volumes": volumes})
    (_, _, kw), = _calls(fake, "estimate_pod")
    assert kw["local_volumes"] == volumes

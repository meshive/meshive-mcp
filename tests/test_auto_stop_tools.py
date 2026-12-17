"""Pod auto-stop: a time stop and an idle stop that stop a pod the way stop_pod does. The pods tool shows it,
create_pod and estimate_pod take it, and set_auto_stop sets, changes, turns off or postpones it."""
import json

import pytest
from meshive.exceptions import AutoStopUnavailableError, ConflictError, MeshiveAPIError

from conftest import FakeMeshive, _pod

pytestmark = pytest.mark.anyio

WS = "0123456789abcdef"
POD = "pod-1"
OP = "test-operation-0001"
CREATE = {"name": "p", "template_id": 457, "gpu_model": "RTX 3060"}
ON = {"timerAt": "2026-12-18T01:00:00Z", "idleMinutes": 30, "idleState": "idle", "idleSince": "2026-12-17T23:00:00Z",
      "idleStopAt": "2026-12-17T23:30:00Z", "idleCheckedAt": "2026-12-17T23:20:00Z",
      "idleSignals": {"gpu": False, "cpu": False, "disk": False, "network": None},
      "stopAt": "2026-12-17T23:30:00Z", "stopKind": "idle", "stopping": False}


def _payload(result):
    return json.loads(result.content[0].text)


def _calls(fake, name):
    return [c for c in fake["last"].calls if c[0] == name]


def _setup(fake, raise_on=None, **attrs):
    def apply(inst):
        for name, value in attrs.items():
            setattr(inst, name, value)
        inst.raise_on.update(raise_on or {})
    fake["setup"] = apply


async def _call(mcp_client, tool, args):
    result = await mcp_client.call_tool(tool, args)
    return result, _payload(result)


def _conflict(code, title="Pod Is Stopped", message="A timer is for one run."):
    return ConflictError(409, message, title=title, raw={"detail": {"title": title, "message": message, "code": code}})


# =====================================================================================================================
# pods: when a pod stops itself
# =====================================================================================================================

async def test_pods_list_shows_auto_stop_only_while_it_is_on(mcp_client, fake, with_key):
    _setup(fake, pods=[_pod("pod-0", fields={"autoStop": ON}), _pod("pod-1"),
                       _pod("pod-2", fields={"autoStop": None})])
    _, body = await _call(mcp_client, "pods", {"workspace": WS})
    items = {p["pod_name"]: p for p in body["items"]}
    assert items["pod-0"]["auto_stop"] == {"timer_at": "2026-12-18T01:00:00+00:00", "idle_minutes": 30,
                                           "idle_state": "idle", "idle_stop_at": "2026-12-17T23:30:00+00:00",
                                           "stop_at": "2026-12-17T23:30:00+00:00", "stop_kind": "idle"}
    assert "auto_stop" not in items["pod-1"] and "auto_stop" not in items["pod-2"]


async def test_one_pod_shows_why_it_is_idle(mcp_client, fake, with_key):
    _setup(fake, pod_fields={"autoStop": {**ON, "stopping": True}})
    _, body = await _call(mcp_client, "pods", {"workspace": WS, "pod": POD})
    auto_stop = body["pod"]["auto_stop"]
    assert auto_stop["idle_signals"] == {"gpu": False, "cpu": False, "disk": False, "network": None}
    assert auto_stop["idle_since"] == "2026-12-17T23:00:00+00:00" and auto_stop["stopping"] is True


async def test_pods_description_explains_auto_stop(mcp_client):
    tools = {t.name: t for t in (await mcp_client.list_tools()).tools}
    assert "`auto_stop`" in tools["pods"].description and "set_auto_stop" in tools["pods"].description


# =====================================================================================================================
# set_auto_stop
# =====================================================================================================================

@pytest.mark.parametrize("args, sent", [
    ({"stop_after_minutes": 120}, {"stop_after_minutes": 120}),
    ({"stop_at": "2026-12-18T01:00:00+09:00"}, {"stop_at": "2026-12-18T01:00:00+09:00"}),
    ({"idle_stop_minutes": 30}, {"idle_stop_minutes": 30}),
    ({"timer_off": True}, {"stop_after_minutes": None}),
    ({"idle_off": True}, {"idle_stop_minutes": None}),
    ({"timer_off": True, "idle_off": True}, {"stop_after_minutes": None, "idle_stop_minutes": None}),
    ({"stop_after_minutes": 60, "idle_off": True}, {"stop_after_minutes": 60, "idle_stop_minutes": None}),
])
async def test_set_auto_stop_sends_only_what_changes(mcp_client, fake, with_key, args, sent):
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "operation_id": OP, **args})
    assert not result.is_error, body
    (_, positional, kwargs), = _calls(fake, "set_auto_stop")
    assert positional == (POD, WS)
    assert kwargs == {**sent, "idempotency_key": OP}
    assert body["pod_name"] == POD and body["workspace"] == WS and "confirmed" not in body
    # Only what is set comes back; a stop that isn't running isn't said to be stopping.
    assert body["auto_stop"] == {"timer_at": "2026-12-18T01:00:00+00:00", "idle_minutes": 30, "idle_state": "active",
                                 "idle_checked_at": "2026-12-17T23:59:00+00:00",
                                 "idle_signals": {"gpu": True, "cpu": False, "disk": None, "network": True},
                                 "stop_at": "2026-12-18T01:00:00+00:00", "stop_kind": "timer"}
    assert "2026-12-18T01:00:00+00:00" in body["next_step"] and "30 idle minutes" in body["next_step"]
    assert "in their time zone" in body["next_step"]


async def test_set_auto_stop_when_everything_is_off(mcp_client, fake, with_key):
    _setup(fake, auto_stop=None)
    _, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "timer_off": True, "idle_off": True,
                                                        "operation_id": OP})
    assert body["auto_stop"] is None and "Auto-stop is off" in body["next_step"]


async def test_keep_running_postpones_alone(mcp_client, fake, with_key):
    _, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "keep_running_minutes": 90, "operation_id": OP})
    (_, positional, kwargs), = _calls(fake, "keep_pod_running")
    assert positional == (POD, WS) and kwargs == {"minutes": 90, "idempotency_key": OP}
    assert not _calls(fake, "set_auto_stop") and body["next_step"].startswith("Postponed.")


@pytest.mark.parametrize("args", [
    {},
    {"keep_running_minutes": 60, "idle_off": True},
    {"keep_running_minutes": 60, "stop_after_minutes": 30},
    {"stop_after_minutes": 30, "stop_at": "2026-12-18T01:00:00+09:00"},
    {"stop_after_minutes": 30, "timer_off": True},
    {"idle_stop_minutes": 30, "idle_off": True},
])
async def test_set_auto_stop_refuses_unclear_arguments(mcp_client, fake, with_key, args):
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "operation_id": OP, **args})
    assert result.is_error and body["code"] == "invalid_argument" and "Nothing was sent" in body["message"]
    assert "last" not in fake                               # refused before any request


async def test_set_auto_stop_needs_an_operation_id(mcp_client, fake, with_key):
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "stop_after_minutes": 60})
    assert result.is_error and body["code"] == "operation_id_required"


async def test_set_auto_stop_takes_no_confirm(mcp_client):
    tools = {t.name: t for t in (await mcp_client.list_tools()).tools}
    tool = tools["set_auto_stop"]
    assert "confirm" not in tool.input_schema["properties"]
    assert tool.annotations.destructive_hint is False and tool.annotations.idempotent_hint is True
    assert "only when the user asks" in tool.description


@pytest.mark.parametrize("error, code, says", [
    (_conflict("auto_stop_timer_pod_stopped"), "auto_stop_pod_stopped", "start the pod first"),
    (_conflict("auto_stop_firing", "Pod Is Stopping", "Auto-stop is already stopping this pod."), "auto_stop_firing",
     "stopping this pod right now"),
    (_conflict("auto_stop_pod_state", "Pod Is Not Running", "Keep running works while the pod is running."),
     "auto_stop_pod_state", "only while the pod is running"),
    (MeshiveAPIError(400, "Pick a stop time at least 5 minutes from now.", title="Invalid Auto-stop",
                     raw={"detail": {"title": "Invalid Auto-stop", "code": "auto_stop_timer_range",
                                     "message": "Pick a stop time at least 5 minutes from now."}}),
     "invalid_auto_stop", "Fix the value"),
    (AutoStopUnavailableError("Auto-stop is turned off on this Meshive server right now, so nothing was changed.",
                              reason="disabled"), "auto_stop_unavailable", "Turning auto-stop off"),
    (AutoStopUnavailableError("This Meshive API server does not support auto-stop yet.", reason="unsupported"),
     "auto_stop_unavailable", "Don't retry"),
])
async def test_set_auto_stop_refusals(mcp_client, fake, with_key, error, code, says):
    _setup(fake, raise_on={"set_auto_stop": error})
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "stop_after_minutes": 60,
                                                             "operation_id": OP})
    assert result.is_error and body["code"] == code and says in body["next_step"], body
    assert "MUST reuse this operation_id" not in body["next_step"]       # a refusal did nothing


@pytest.mark.parametrize("stop_at", ["2026-12-18T01:00:00", "tomorrow at one", ""])
async def test_a_stop_time_without_a_time_zone_is_refused_before_sending(mcp_client, fake, with_key, stop_at):
    for tool, args in (("set_auto_stop", {"pod": POD, "operation_id": OP}), ("create_pod", CREATE),
                       ("estimate_pod", CREATE)):
        result, body = await _call(mcp_client, tool, {**args, "stop_at": stop_at})
        assert result.is_error and body["code"] == "invalid_argument" and "time zone offset" in body["message"], tool
    assert "last" not in fake or not {c[0] for c in fake["last"].calls} & {"set_auto_stop", "create_pod",
                                                                          "estimate_pod"}


async def test_a_stop_time_with_z_is_accepted(mcp_client, fake, with_key):
    await _call(mcp_client, "set_auto_stop", {"pod": POD, "stop_at": "2026-12-18T01:00:00Z", "operation_id": OP})
    assert _calls(fake, "set_auto_stop")[0][2]["stop_at"] == "2026-12-18T01:00:00Z"


async def test_set_auto_stop_naive_time_from_the_sdk_is_an_invalid_argument(mcp_client, fake, with_key):
    _setup(fake, raise_on={"set_auto_stop": ValueError("stop_at needs a time zone")})
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "stop_at": "2026-12-18T01:00:00+09:00",
                                                             "operation_id": OP})
    assert result.is_error and body["code"] == "invalid_argument" and "time zone" in body["message"]


async def test_set_auto_stop_with_an_sdk_that_predates_it(mcp_client, fake, with_key, monkeypatch):
    monkeypatch.delattr(FakeMeshive, "set_auto_stop")
    result, body = await _call(mcp_client, "set_auto_stop", {"pod": POD, "idle_stop_minutes": 30,
                                                             "operation_id": OP})
    assert result.is_error and body["code"] == "auto_stop_unavailable" and body["reason"] == "unsupported"


async def test_set_auto_stop_finds_the_pod_by_its_name(mcp_client, fake, with_key):
    _setup(fake, pods=[_pod("0123456789abcdef-0", fields={"userAlias": "trainer"})])
    await _call(mcp_client, "set_auto_stop", {"pod": "trainer", "idle_stop_minutes": 30, "operation_id": OP})
    assert _calls(fake, "set_auto_stop")[0][1] == ("0123456789abcdef-0", WS)


# =====================================================================================================================
# create_pod and estimate_pod
# =====================================================================================================================

async def test_create_pod_preview_and_confirm_carry_auto_stop(mcp_client, fake, with_key):
    args = {**CREATE, "stop_after_minutes": 120, "idle_stop_minutes": 30}
    _, preview = await _call(mcp_client, "create_pod", args)
    assert preview["confirmed"] is False
    assert ("It stops itself (auto-stop) 120 minutes after it starts running, or after 30 minutes with no GPU, CPU, "
            "disk or network use.") in preview["question"]
    assert {k: _calls(fake, "estimate_pod")[-1][2][k] for k in ("stop_after_minutes", "idle_stop_minutes")} == {
        "stop_after_minutes": 120, "idle_stop_minutes": 30}
    result, body = await _call(mcp_client, "create_pod", {**args, "confirm": True, "operation_id": OP})
    assert not result.is_error, body
    sent = _calls(fake, "create_pod")[-1][2]
    assert (sent["stop_after_minutes"], sent["idle_stop_minutes"]) == (120, 30) and "stop_at" not in sent


async def test_create_pod_without_auto_stop_sends_none(mcp_client, fake, with_key):
    await _call(mcp_client, "create_pod", {**CREATE, "confirm": True, "operation_id": OP})
    assert not set(_calls(fake, "create_pod")[-1][2]) & {"stop_after_minutes", "stop_at", "idle_stop_minutes"}


async def test_estimate_pod_says_the_auto_stop(mcp_client, fake, with_key):
    _, body = await _call(mcp_client, "estimate_pod", {**CREATE, "stop_at": "2026-12-18T01:00:00+09:00"})
    assert "It stops itself (auto-stop) at 2026-12-18T01:00:00+09:00." in body["next_step"]
    assert _calls(fake, "estimate_pod")[-1][2]["stop_at"] == "2026-12-18T01:00:00+09:00"


async def test_create_pod_refuses_two_time_stops(mcp_client, fake, with_key):
    result, body = await _call(mcp_client, "create_pod", {**CREATE, "stop_after_minutes": 60,
                                                          "stop_at": "2026-12-18T01:00:00+09:00"})
    assert result.is_error and body["code"] == "invalid_argument"
    assert not _calls(fake, "estimate_pod") and not _calls(fake, "create_pod")


async def test_create_pod_with_an_sdk_that_predates_auto_stop(mcp_client, fake, with_key, monkeypatch):
    """An older SDK has no auto-stop arguments: the user hears that, and nothing goes ahead without it."""
    monkeypatch.delattr(FakeMeshive, "set_auto_stop")
    for tool in ("estimate_pod", "create_pod"):
        result, body = await _call(mcp_client, tool, {**CREATE, "idle_stop_minutes": 30})
        assert result.is_error and body["code"] == "auto_stop_unavailable"
        assert "Never create a pod without the auto-stop the user asked for on your own" in body["next_step"]
    assert not _calls(fake, "estimate_pod") and not _calls(fake, "create_pod")


async def test_create_pod_when_the_server_cant_auto_stop(mcp_client, fake, with_key):
    _setup(fake, raise_on={"create_pod": AutoStopUnavailableError("Auto-stop is turned off.", reason="disabled")})
    result, body = await _call(mcp_client, "create_pod", {**CREATE, "stop_after_minutes": 60, "confirm": True,
                                                          "operation_id": OP})
    assert result.is_error and body["code"] == "auto_stop_unavailable" and body["reason"] == "disabled"
    assert "Nothing was created or changed" in body["next_step"]
    assert "MUST reuse this operation_id" not in body["next_step"]


async def test_create_pod_out_of_range_auto_stop(mcp_client, fake, with_key):
    refused = MeshiveAPIError(400, "The timer must be between 5 minutes and 7 days.", title="Invalid Auto-stop",
                              raw={"detail": {"title": "Invalid Auto-stop", "code": "auto_stop_timer_range",
                                              "message": "The timer must be between 5 minutes and 7 days."}})
    _setup(fake, raise_on={"create_pod": refused})
    result, body = await _call(mcp_client, "create_pod", {**CREATE, "stop_after_minutes": 2, "confirm": True,
                                                          "operation_id": OP})
    assert result.is_error and body["code"] == "invalid_auto_stop" and body["server_code"] == "auto_stop_timer_range"

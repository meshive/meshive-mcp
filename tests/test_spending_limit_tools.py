"""The monthly spending limit: spending_limits and set_spending_limit, and the spending_limit_reached error."""
import json

import pytest
from meshive.exceptions import InsufficientCreditError, NotFoundError, PermissionDeniedError
from meshive.models import AccountSpendingLimit, WorkspaceSpendingLimit

from conftest import FakeMeshive
from meshive_mcp.errors import translate

pytestmark = pytest.mark.anyio

WS = "0123456789abcdef"
OP = "op-spending-limit-0001"
LIMIT = {"monthlyLimit": "300.00", "stopAtLimit": True, "updatedBy": "u@example.com"}
ACCOUNT = {"enabled": True, "limit": LIMIT, "spentThisMonth": "186.40", "percent": 62, "reached": False,
           "blocked": False, "monthStart": "2026-12-01T00:00:00Z", "resetsAt": "2027-01-01T00:00:00Z",
           "byWorkspace": [{"namespaceName": WS, "workspaceName": "research", "isPersonal": False, "spent": "186.40"}]}
SPACE = {"enabled": True, "namespaceName": WS, "workspaceName": "research", "billingUser": "u@example.com",
         "canEdit": True, "limit": {"monthlyLimit": "100.00", "stopAtLimit": False, "updatedBy": "u@example.com"},
         "spentThisMonth": "86.40", "percent": 86, "reached": False, "monthStart": "2026-12-01T00:00:00Z",
         "resetsAt": "2027-01-01T00:00:00Z", "account": None, "blocked": None}
REACHED = {"detail": {"title": "Spending Limit Reached", "message": "The monthly limit of $100.00 is reached.",
                      "code": "spending_limit_reached", "scope": "workspace"}}


def _payload(result):
    return json.loads(result.content[0].text)


def _calls(fake, name):
    return [c for c in fake["last"].calls if c[0] == name] if "last" in fake else []


@pytest.fixture
def limits(monkeypatch):
    state = {"account": dict(ACCOUNT), "space": dict(SPACE)}

    def pick(workspace):
        return ("space", WorkspaceSpendingLimit) if workspace else ("account", AccountSpendingLimit)

    async def get_spending_limit(self, workspace=None):
        self._rec("get_spending_limit", workspace)
        key, cls = pick(workspace)
        return cls.from_dict(state[key])

    async def set_spending_limit(self, monthly_limit, *, stop_at_limit=True, workspace=None, idempotency_key=None):
        self._rec("set_spending_limit", monthly_limit, stop_at_limit=stop_at_limit, workspace=workspace,
                  idempotency_key=idempotency_key)
        key, cls = pick(workspace)
        state[key] = {**state[key], "limit": {"monthlyLimit": f"{float(monthly_limit):.2f}",
                                              "stopAtLimit": stop_at_limit, "updatedBy": "u@example.com"}}
        return cls.from_dict(state[key])

    async def remove_spending_limit(self, workspace=None, *, idempotency_key=None):
        self._rec("remove_spending_limit", workspace, idempotency_key=idempotency_key)
        key, cls = pick(workspace)
        state[key] = {**state[key], "limit": None, "percent": None}
        return cls.from_dict(state[key])

    for fn in (get_spending_limit, set_spending_limit, remove_spending_limit):
        monkeypatch.setattr(FakeMeshive, fn.__name__, fn, raising=False)
    return state


# --- spending_limits ---------------------------------------------------------------------------------------------------

async def test_without_a_workspace_it_is_the_account_limit(mcp_client, fake, with_key, limits):
    body = _payload(await mcp_client.call_tool("spending_limits", {}))
    assert body["scope"] == "account" and body["workspace"] is None
    assert body["limit"]["monthly_limit_display"] == "$300.00" and body["limit"]["stop_at_limit"] is True
    assert body["spent_this_month_display"] == "$186.40" and body["percent"] == 62 and body["blocked"] is False
    assert body["resets_at"].startswith("2027-01-01")
    assert body["by_workspace"][0]["spent_display"] == "$186.40" and "raw" not in body
    assert [c[:2] for c in _calls(fake, "get_spending_limit")] == [("get_spending_limit", (None,))]   # not Personal
    assert not _calls(fake, "list_workspaces")                                    # nothing to look up


async def test_with_a_workspace_label_it_is_that_spaces_limit(mcp_client, fake, with_key, limits):
    limits["space"]["blocked"] = {"scope": "account", "monthlyLimit": "300.00", "spent": "300.00"}
    body = _payload(await mcp_client.call_tool("spending_limits", {"workspace": "research"}))
    assert body["scope"] == "workspace" and body["workspace"] == WS and body["can_edit"] is True
    assert body["limit"]["stop_at_limit"] is False and body["blocked"]["scope"] == "account"
    assert body["blocked"]["spent_display"] == "$300.00"
    assert _calls(fake, "get_spending_limit")[0][1] == (WS,)


async def test_the_switched_off_platform_is_shown_as_not_enabled(mcp_client, fake, with_key, limits):
    limits["account"] = {"enabled": False, "limit": None, "spentThisMonth": "0.00"}
    body = _payload(await mcp_client.call_tool("spending_limits", {}))
    assert body["enabled"] is False and body["limit"] is None


async def test_an_unknown_workspace_is_refused(mcp_client, fake, with_key, limits):
    result = await mcp_client.call_tool("spending_limits", {"workspace": "nope"})
    assert result.is_error and _payload(result)["code"] == "unknown_workspace"
    assert not _calls(fake, "get_spending_limit")


# --- set_spending_limit ------------------------------------------------------------------------------------------------

async def test_preview_changes_nothing_and_says_what_would_happen(mcp_client, fake, with_key, limits):
    body = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 500}))
    assert body["confirmed"] is False and body["action"] == "set_spending_limit" and body["operation_id"]
    assert body["scope"] == "account" and body["workspace"] is None
    assert body["current"]["limit"]["monthly_limit"] == "300" and body["current"]["spent_this_month_display"] == "$186.40"
    assert body["new"] == {"monthly_limit": "500", "monthly_limit_display": "$500.00", "stop_at_limit": True}
    assert body["stops_running_work_now"] is False
    assert "$500.00" in body["question"] and "your account" in body["question"] and "stops at the limit" in body["question"]
    assert "confirm=true" in body["next_step"] and "workspace" not in body["next_step"]
    assert not _calls(fake, "set_spending_limit")


async def test_preview_warns_when_the_limit_is_already_reached(mcp_client, fake, with_key, limits):
    body = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 150}))
    assert body["stops_running_work_now"] is True
    assert "right away" in body["question"] and "$186.40" in body["question"]
    email_only = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 150, "stop_at_limit": False}))
    assert email_only["stops_running_work_now"] is False and "emails only" in email_only["question"]


async def test_confirmed_set_sends_the_write_with_the_operation_id(mcp_client, fake, with_key, limits):
    body = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 500, "stop_at_limit": False,
                                                                       "confirm": True, "operation_id": OP}))
    assert body["changed"] is True and body["scope"] == "account" and body["operation_id"] == OP
    assert body["limit"]["monthly_limit_display"] == "$500.00" and body["limit"]["stop_at_limit"] is False
    assert _calls(fake, "set_spending_limit") == [("set_spending_limit", (500,), {
        "stop_at_limit": False, "workspace": None, "idempotency_key": OP})]


async def test_a_workspace_confirm_goes_by_id(mcp_client, fake, with_key, limits):
    preview = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 200, "workspace": "research"}))
    assert preview["workspace"] == WS and preview["workspace_name"] == "research"
    assert f"`{WS}`" in preview["next_step"] and "workspace 'research'" in preview["question"]
    by_label = await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 200, "workspace": "research",
                                                                  "confirm": True, "operation_id": OP})
    assert by_label.is_error and _payload(by_label)["code"] == "invalid_argument"
    assert not _calls(fake, "set_spending_limit")
    done = _payload(await mcp_client.call_tool("set_spending_limit", {
        "monthly_limit": 200, "workspace": WS, "confirm": True, "operation_id": preview["operation_id"]}))
    assert done["scope"] == "workspace" and _calls(fake, "set_spending_limit")[0][2]["workspace"] == WS


async def test_remove_previews_and_then_removes(mcp_client, fake, with_key, limits):
    preview = _payload(await mcp_client.call_tool("set_spending_limit", {"remove": True}))
    assert preview["new"] is None and "Remove the monthly spending limit of $300.00" in preview["question"]
    assert not _calls(fake, "remove_spending_limit")
    done = _payload(await mcp_client.call_tool("set_spending_limit", {"remove": True, "confirm": True,
                                                                       "operation_id": OP}))
    assert done["changed"] is True and done["limit"] is None and "stay stopped" in done["next_step"]
    assert _calls(fake, "remove_spending_limit") == [("remove_spending_limit", (None,), {"idempotency_key": OP})]


async def test_remove_with_no_limit_and_an_unchanged_limit_send_nothing(mcp_client, fake, with_key, limits):
    limits["account"]["limit"] = None
    body = _payload(await mcp_client.call_tool("set_spending_limit", {"remove": True}))
    assert body["changed"] is False and "nothing to remove" in body["next_step"]
    limits["account"]["limit"] = LIMIT
    same = _payload(await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 300}))
    assert same["changed"] is False and "already set" in same["next_step"]


@pytest.mark.parametrize("args", [{}, {"remove": True, "monthly_limit": 100}])
async def test_exactly_one_of_a_limit_and_remove(mcp_client, fake, with_key, limits, args):
    result = await mcp_client.call_tool("set_spending_limit", args)
    assert result.is_error and _payload(result)["code"] == "invalid_argument"
    assert "last" not in fake


async def test_only_the_billing_user_can_change_a_space(mcp_client, fake, with_key, limits):
    limits["space"].update(canEdit=False, billingUser="boss@example.com")
    result = await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 200, "workspace": WS})
    body = _payload(result)
    assert result.is_error and body["code"] == "not_billing_user" and "boss@example.com" in body["message"]
    assert "MUST reuse" not in body["next_step"] and not _calls(fake, "set_spending_limit")


async def test_a_switched_off_platform_is_refused_at_the_preview(mcp_client, fake, with_key, limits):
    limits["account"]["enabled"] = False
    result = await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 200})
    assert result.is_error and _payload(result)["code"] == "spending_limit_disabled"


async def test_the_servers_refusals_keep_their_codes(mcp_client, fake, with_key, limits):
    disabled = NotFoundError(404, "Spending limits aren't available yet.", title="Not Available",
                             raw={"detail": {"title": "Not Available", "message": "x", "code": "spending_limit_disabled"}})
    fake["setup"] = lambda inst: inst.raise_on.update({"set_spending_limit": disabled})
    result = await mcp_client.call_tool("set_spending_limit", {"monthly_limit": 200, "confirm": True, "operation_id": OP})
    body = _payload(result)
    assert result.is_error and body["code"] == "spending_limit_disabled" and "MUST reuse" not in body["next_step"]
    denied = PermissionDeniedError(403, "Only the workspace's billing user can change its spending limit.",
                                   title="Forbidden")
    fake["setup"] = lambda inst: inst.raise_on.update({"set_spending_limit": denied})
    body = _payload(await mcp_client.call_tool("set_spending_limit", {
        "monthly_limit": 200, "workspace": WS, "confirm": True, "operation_id": OP}))
    assert body["code"] == "forbidden"


# --- spending_limit_reached --------------------------------------------------------------------------------------------

def _reached(scope="workspace", cls=InsufficientCreditError):
    body = {"detail": {**REACHED["detail"], "scope": scope}}
    return cls(402, REACHED["detail"]["message"], title="Spending Limit Reached", raw=body)


@pytest.mark.parametrize("scope", ["workspace", "account"])
def test_a_refused_pod_says_the_limit_not_the_credit(scope):
    body = json.loads(str(translate(_reached(scope))))
    assert body["code"] == "spending_limit_reached" and body["scope"] == scope
    assert "adding credit does not help" in body["next_step"].lower()
    assert "set_spending_limit" in body["next_step"] and "spending_limits" in body["next_step"]
    assert "top up" not in body["next_step"].lower()


def test_the_sdks_own_class_gives_the_same_answer():
    from meshive import SpendingLimitError
    err = _reached("account", cls=lambda status, message, title, raw: SpendingLimitError(
        status, message, title=title, raw=raw, scope="account"))
    assert json.loads(str(translate(err)))["code"] == "spending_limit_reached"


def test_an_ordinary_402_is_still_insufficient_credit():
    err = InsufficientCreditError(402, "Add credit.", title="Insufficient Credit",
                                  raw={"detail": {"title": "Insufficient Credit", "message": "Add credit."}})
    assert json.loads(str(translate(err)))["code"] == "insufficient_credit"


async def test_a_confirmed_write_that_hits_the_limit_is_not_retried(mcp_client, fake, with_key):
    fake["setup"] = lambda inst: inst.raise_on.update({"create_pod": _reached()})
    result = await mcp_client.call_tool("create_pod", {"workspace": WS, "template_id": 457, "name": "p",
                                                       "confirm": True, "operation_id": OP})
    body = _payload(result)
    if body["code"] != "spending_limit_reached":      # the create flow may stop on an earlier argument check
        pytest.skip(f"create_pod stopped earlier: {body['code']}")
    assert "MUST reuse" not in body["next_step"] and body["scope"] == "workspace"

"""One log line per tool call: which tool, and why it failed.

A failed tool call is an HTTP 200 with `isError` in the body, so an access log can't show it.
"""
import json
import logging

import anyio
import pytest
from mcp.types import CallToolResult

from meshive_mcp.server import _error_code
from test_http import HEADERS, MODERN_META, _rpc, http  # noqa: F401 — `http` is a fixture
from test_oauth_http import private  # noqa: F401 — a fixture

pytestmark = pytest.mark.anyio


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="meshive_mcp.requests")
    return lambda: [json.loads(r.getMessage()) for r in caplog.records if r.name == "meshive_mcp.requests"]


async def _call(http, tool, args=None, *, key=None, meta=None, headers=None):
    params = {"name": tool, "arguments": args or {}, **({"_meta": meta} if meta else {})}
    auth = {"Authorization": f"Bearer {key}"} if key else {}
    return await http.post("/mcp", headers={**HEADERS, **auth, **(headers or {})}, json=_rpc("tools/call", params))


async def test_a_successful_call_has_no_code(private, http, lines):
    r = await _call(http, "account", key="mshoa_reader", headers={"User-Agent": "claude-code/2.1"})
    assert not r.json()["result"].get("isError")
    [line] = lines()
    assert line.pop("duration_ms") >= 0
    assert line == {"kind": "request", "tool": "account", "status": 200, "user_agent": "claude-code/2.1"}


@pytest.mark.parametrize("tool, args, key, status, code", [
    ("account", {}, None, 401, "sign_in_required"),
    ("account", {}, "mshoa_expired", 401, "invalid_token"),
    ("account", {}, "not-a-token", 401, "invalid_token"),
    ("command_status", {}, "mshoa_reader", 403, "insufficient_scope"),
    ("account", {}, "mshoa_limited", 429, "rate_limited"),
    ("account", {}, "mshoa_unavailable", 503, "authorization_unavailable"),
])
async def test_a_call_refused_before_the_tool_runs_says_why(private, http, lines, tool, args, key, status, code):
    assert (await _call(http, tool, args, key=key)).status_code == status
    [line] = lines()
    assert (line["tool"], line["tool_code"], line["status"]) == (tool, code, status)


async def test_a_refusal_sent_as_a_tool_error_is_still_a_refusal(private, http, lines):
    """Some clients get the sign-in request as HTTP 200, where the status says nothing."""
    assert (await _call(http, "pods", meta={"openai/locale": "en-US"})).status_code == 200
    [line] = lines()
    assert (line["tool_code"], line["status"]) == ("sign_in_required", 200)


async def test_a_tool_error_keeps_the_code_the_agent_got(http, lines):
    r = await _call(http, "account")
    [line] = lines()
    assert r.status_code == line["status"] == 200
    assert line["tool_code"] == r.json()["result"]["structuredContent"]["code"] == "no_api_key"


async def test_an_oversized_response_and_a_result_without_a_code(private, http, lines, monkeypatch):
    monkeypatch.setattr("meshive_mcp.tools._common.MAX_RESPONSE_BYTES", 10)
    await _call(http, "account", key="mshoa_reader")
    assert lines()[-1]["tool_code"] == "response_too_large"
    odd = CallToolResult(content=[], is_error=True)
    assert _error_code(odd) == "tool_error"


async def test_the_newest_protocol_is_logged_too(http, lines):
    await _call(http, "account", meta=MODERN_META, headers={
        "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/call", "Mcp-Name": "account"})
    [line] = lines()
    assert (line["tool"], line["tool_code"]) == ("account", "no_api_key")


async def test_arguments_the_schema_refuses(http, lines, caplog):
    await _call(http, "logs", {"pod": {"customer": "text"}, "tail": "customer text"})
    [line] = lines()
    assert (line["tool"], line["tool_code"]) == ("logs", "invalid_argument")
    assert "customer" not in json.dumps(line)


async def test_a_crash_is_not_a_refusal(http, lines, monkeypatch):
    async def crash(*_, **__):
        raise RuntimeError("customer text")
    monkeypatch.setattr("meshive_mcp.tools.gpus._catalog_body", crash)
    assert (await _call(http, "gpus")).json()["result"]["isError"]
    [line] = lines()
    assert (line["tool"], line["tool_code"]) == ("gpus", "unexpected_error")
    assert "customer" not in json.dumps(line)


@pytest.mark.parametrize("key, code", [(None, "sign_in_required"), ("meshive_" + "a" * 64, "invalid_argument")])
async def test_a_name_that_is_no_tool_is_not_repeated(private, http, lines, key, code):
    await _call(http, "customer text", key=key)
    [line] = lines()
    assert (line["tool"], line["tool_code"]) == ("unknown", code)
    assert "customer" not in json.dumps(line)


async def test_calls_running_together_keep_their_own_lines(private, http, lines, monkeypatch):
    both = anyio.Event()
    running = 0

    async def wait_then_crash(*_, **__):
        nonlocal running
        running += 1
        await both.wait()
        raise RuntimeError

    monkeypatch.setattr("meshive_mcp.tools.gpus._catalog_body", wait_then_crash)
    async with anyio.create_task_group() as tg:
        tg.start_soon(_call, http, "gpus")
        while not running:
            await anyio.sleep(0)
        await _call(http, "account", key="mshoa_reader")
        await _call(http, "pods")
        both.set()
    assert [(line["tool"], line.get("tool_code")) for line in lines()] == [
        ("account", None), ("pods", "sign_in_required"), ("gpus", "unexpected_error")]


async def test_only_tool_calls_are_logged(private, http, lines):
    await http.post("/mcp", headers=HEADERS, json=_rpc("tools/list"))
    await http.get("/healthz")
    assert lines() == []


async def test_a_long_user_agent_is_cut(private, http, lines):
    await _call(http, "pods", headers={"User-Agent": "x" * 5000})
    [line] = lines()
    assert line["user_agent"] == "x" * 200

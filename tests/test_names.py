"""Tools take a resource's name as well as its id. A tool body only ever sees ids (meshive_mcp/names.py)."""
import inspect
import json
from types import SimpleNamespace

import pytest

from meshive_mcp import names

OP = {"operation_id": "names-operation-01"}

pytestmark = pytest.mark.anyio


def _payload(result):
    return json.loads(result.content[0].text)


def _client(**rows):
    """A client whose get_* answer a name with its id, and whose list_* return `rows`."""
    calls = []

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        def __getattr__(self, method):
            async def call(*args, **kwargs):
                calls.append((method, args, kwargs))
                value = rows[method]
                return value
            return call
    return Client, calls


async def _resolve(tool, arguments, **rows):
    client, calls = _client(**rows)
    await names.resolve_arguments(tool, arguments, client)
    return arguments, calls


async def test_ids_are_never_looked_up():
    given = {"serving": 5, "workspace": None, "confirm": True}
    assert await _resolve("delete_serving", dict(given)) == (given, [])
    arguments, calls = await _resolve("delete_tasks", {"tasks": ["task_a1", "task_b2"], "confirm": True})
    assert arguments["tasks"] == ["task_a1", "task_b2"] and calls == []
    arguments, calls = await _resolve("delete_serving", {"serving": "5", "confirm": True})
    assert arguments["serving"] == 5 and calls == []                      # digits are the id
    arguments, calls = await _resolve("submit_task", {"output_bucket": "managed"})
    assert arguments["output_bucket"] == "managed" and calls == []


async def test_names_become_ids_in_the_tools_workspace():
    arguments, calls = await _resolve("delete_serving", {"serving": "Qwen3", "confirm": False},
                                      get_serving=SimpleNamespace(serving_id=7))
    assert arguments["serving"] == 7 and calls == [("get_serving", ("Qwen3",), {})]
    arguments, calls = await _resolve("tasks", {"task": " nightly ", "workspace": "research"},
                                      get_task=SimpleNamespace(task_id="task_9"))
    assert arguments["task"] == "task_9" and calls == [("get_task", ("nightly",), {"workspace": "research"})]
    tokens = [SimpleNamespace(token_id=3, label="Prod"), SimpleNamespace(token_id=4, label="dev")]
    arguments, _ = await _resolve("register_model", {"hf_token_id": "prod"}, list_hf_tokens=tokens)
    assert arguments["hf_token_id"] == 3
    arguments, _ = await _resolve("delete_credential", {"kind": "hf_token", "credential_id": "dev", "workspace": "w"},
                                  list_hf_tokens=tokens)
    assert arguments["credential_id"] == 4


async def test_a_confirmed_change_needs_the_previewed_id():
    """Between the preview and the confirmation a name can move to another resource."""
    for tool, arguments in (("delete_serving", {"serving": "Qwen3"}), ("delete_tasks", {"tasks": ["task_1", "nightly"]}),
                            ("delete_machine", {"machine": "gpu-box"}), ("revoke_inference_key", {"key_id": "ci"}),
                            ("delete_credential", {"kind": "secret", "credential_id": "WANDB"})):
        with pytest.raises(Exception) as refused:
            await _resolve(tool, {**arguments, "confirm": True})
        body = json.loads(str(refused.value))
        assert body["code"] == "invalid_argument" and "Nothing was sent" in body["next_step"], tool
    # what a tool only refers to may stay a name
    arguments, _ = await _resolve("create_pod", {"template_id": "PyTorch", "confirm": True},
                                  get_template=SimpleNamespace(template_id=12))
    assert arguments["template_id"] == 12


async def test_nothing_is_guessed():
    twice = [SimpleNamespace(webhook_id=1, label="ops"), SimpleNamespace(webhook_id=2, label="OPS")]
    for name, code, ids in (("ops", "ambiguous_name", [1, 2]), ("nope", "not_found", [1, 2])):
        with pytest.raises(Exception) as refused:
            await _resolve("delete_webhook", {"webhook": name}, list_webhooks=twice)
        body = json.loads(str(refused.value))
        assert body["code"] == code and [c["id"] for c in body["candidates"]] == ids
    with pytest.raises(Exception, match="workspace='all'"):
        await _resolve("tasks", {"task": "nightly", "workspace": "all"})


async def test_a_tool_is_called_with_the_id(mcp_client, fake, with_key):
    """End to end through the tool layer, with the schema accepting a string."""
    async def get_serving(self, serving, **where):
        self._rec("get_serving", serving, **where)
        from meshive.models import Serving
        return Serving.from_dict({"id": 7, "namespaceName": "0123456789abcdef", "modelName": "Qwen3", "status": "active"})
    fake["setup"] = lambda inst: setattr(inst, "get_serving", get_serving.__get__(inst))
    body = _payload(await mcp_client.call_tool("delete_serving", {"serving": "Qwen3", **OP}))
    assert body["confirmed"] is False and "#7" in body["question"]
    refused = await mcp_client.call_tool("delete_serving", {"serving": "Qwen3", "confirm": True, **OP})
    assert refused.is_error and _payload(refused)["code"] == "invalid_argument"


# Arguments that name something without a display name, or have their own rules (workspace.py, write_endpoints._key).
DECIDED = {"operation_id", "run_id", "upload_id", "file_ids", "message_ids", "maintenance_id", "connection_id",
           "request_id", "delivery_id", "transaction_id", "guide_id", "credential_id", "key_id"}


async def test_every_id_argument_is_decided(mcp_client):
    undecided = set()
    for tool in (await mcp_client.list_tools()).tools:
        for name, schema in tool.input_schema["properties"].items():
            known = name in names.ARGUMENTS or (tool.name, name) in names.BY_TOOL
            if (name.endswith("_id") or name.endswith("_ids")) and not known and name not in DECIDED:
                undecided.add((tool.name, name))
            if known and name != "tasks" and (tool.name, name) != ("set_watched_folders", "template"):  # its folders
                types = json.dumps(schema)
                assert '"string"' in types, f"{tool.name}.{name} does not accept a name: {types[:200]}"
    assert not undecided


def test_the_kinds_use_methods_the_sdk_has():
    from meshive import AsyncMeshive
    for kind, entry in names.KINDS.items():
        method = inspect.getclosurevars(entry.fetch).nonlocals["method"]
        assert hasattr(AsyncMeshive, method), (kind, method)

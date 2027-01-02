"""P1 operation identity, loss consent and bounded opaque output regressions."""
import json
from decimal import Decimal

import httpx
import pytest
from meshive.models import Pod
from meshive_mcp.money import hourly
from meshive_mcp.serialize import normalize_number, to_dict
from meshive_mcp.tools._common import MAX_RESPONSE_BYTES, _bounded_result

pytestmark = pytest.mark.anyio


def payload(result):
    return json.loads(result.content[0].text)


def writes(fake, method):
    return [c for c in fake['last'].calls if c[0] == method]


async def test_preview_key_is_required_and_reused_on_reinvocation(mcp_client, fake, with_key):
    args = {'name': 'p', 'template_id': 457}
    preview = payload(await mcp_client.call_tool('create_pod', args))
    op = preview['operation_id']
    refused = payload(await mcp_client.call_tool('create_pod', {**args, 'confirm': True}))
    assert refused['code'] == 'operation_id_required' and not writes(fake, 'create_pod')
    for _ in range(2):
        result = payload(await mcp_client.call_tool('create_pod', {**args, 'confirm': True, 'operation_id': op}))
        assert result['operation_id'] == op
        assert writes(fake, 'create_pod')[0][2]['idempotency_key'] == op


async def test_asking_stop_pod_for_a_preview_does_not_stop_the_pod(mcp_client, fake, with_key):
    """Arguments a tool doesn't take are dropped, so stop_pod(confirm=false) used to stop the pod."""
    result = await mcp_client.call_tool('stop_pod', {
        'pod': 'pod-1', 'confirm': False, 'operation_id': 'stop-preview-0001'})
    assert 'last' not in fake or not writes(fake, 'stop_pod')
    refused = payload(result)
    assert result.is_error and refused['code'] == 'no_preview'
    assert 'Nothing was sent' in refused['message'] and 'without `confirm`' in refused['next_step']


async def test_every_write_without_a_confirm_step_refuses_confirm(mcp_client, fake, with_key):
    tools = (await mcp_client.list_tools()).tools
    at_once = [t.name for t in tools if not t.annotations.read_only_hint and 'confirm' not in t.input_schema['properties']]
    assert {'stop_pod', 'restart_pod', 'stop_task', 'run_command'} <= set(at_once)
    for name in at_once:
        for value in (False, True):
            result = await mcp_client.call_tool(name, {'confirm': value})
            assert result.is_error and payload(result)['code'] == 'no_preview', name


async def test_a_read_still_ignores_confirm(mcp_client, fake, with_key):
    assert not (await mcp_client.call_tool('workspaces', {'confirm': False})).is_error


async def test_unknown_write_error_retains_original_key(mcp_client, fake, with_key):
    def setup(client):
        client.raise_on['submit_task'] = httpx.ReadTimeout('offline')
    fake['setup'] = setup
    result = payload(await mcp_client.call_tool('submit_task', {
        'name': 't', 'script': 'pass', 'image': 'image', 'cpu_preset': 'micro-2c8g',
        'confirm': True, 'operation_id': 'task-timeout-0001'}))
    assert result['operation_id'] == 'task-timeout-0001'
    assert 'MUST reuse' in result['next_step'] and 'new operation' in result['next_step']
    assert writes(fake, 'submit_task')[0][2]['idempotency_key'] == 'task-timeout-0001'


async def test_write_cut_off_by_the_api_retains_original_key(mcp_client, fake, with_key):
    # The API closes the connection without an answer when its worker restarts mid-request; the write may have landed.
    def setup(client):
        client.raise_on['submit_task'] = httpx.RemoteProtocolError('Server disconnected without sending a response.')
    fake['setup'] = setup
    result = payload(await mcp_client.call_tool('submit_task', {
        'name': 't', 'script': 'pass', 'image': 'image', 'cpu_preset': 'micro-2c8g',
        'confirm': True, 'operation_id': 'task-cutoff-0001'}))
    assert result['code'] == 'temporarily_unavailable' and result['operation_id'] == 'task-cutoff-0001'
    assert 'MUST reuse' in result['next_step'] and 'new operation' in result['next_step']
    assert writes(fake, 'submit_task')[0][2]['idempotency_key'] == 'task-cutoff-0001'


@pytest.mark.parametrize('placement', ['any_node', 'wait_any_node'])
async def test_moving_placements_require_separate_data_loss_consent(mcp_client, fake, with_key, placement):
    # wait_any_node may also land on another machine, so it needs the same consent as any_node.
    def setup(client):
        for pod in client.pods:
            pod.has_unpreserved_workspace = True
    fake['setup'] = setup
    args = {'pod': 'pod-2', 'placement': placement, 'confirm': True, 'operation_id': 'move-pod-0001'}
    blocked = payload(await mcp_client.call_tool('start_pod', args))
    assert blocked['confirmed'] is False and blocked['requires_data_loss_consent'] is True
    assert 'deletes its scratch disk' in blocked['question'] and not writes(fake, 'start_pod')
    result = payload(await mcp_client.call_tool('start_pod', {**args, 'allow_data_loss': True}))
    assert result['accepted'] is True
    assert writes(fake, 'start_pod')[0][2]['allow_data_loss'] is True
    assert writes(fake, 'start_pod')[0][2]['placement'] == placement


@pytest.mark.parametrize('placement', ['same_node', 'wait_same_node'])
async def test_same_machine_placements_need_no_data_loss_consent(mcp_client, fake, with_key, placement):
    # The fake pod doesn't say whether its workspace is preserved (None), which a moving placement treats as a loss.
    result = payload(await mcp_client.call_tool('start_pod', {'pod': 'pod-2', 'placement': placement, 'confirm': True,
                                                              'operation_id': 'stay-pod-0001'}))
    assert result['accepted'] is True and writes(fake, 'start_pod')[0][2]['allow_data_loss'] is False


def test_strings_are_opaque_and_numeric_formatting_cannot_expand_exponents():
    data = {'label': '1.0', 'logs': ['1e999999', '1e99999999999999'], 'script': '0E-8'}
    assert to_dict(data) == data
    for value in data['logs']:
        assert normalize_number(value) == value
        assert len(to_dict(Decimal(value))) < 128
        assert hourly(value) == '-'
    pod = Pod.from_dict({'podName': '1.0', 'userAlias': '1.0', 'hasUnpreservedWorkspace': True})
    assert to_dict(pod)['user_alias'] == '1.0' and to_dict(pod)['has_unpreserved_workspace'] is True


def test_final_envelope_size_is_bounded_including_multibyte_text():
    result = _bounded_result({'logs': ['€' * MAX_RESPONSE_BYTES], 'operation_id': 'retained-key-0001'})
    assert result.is_error and payload(result)['code'] == 'response_too_large'
    assert payload(result)['operation_id'] == 'retained-key-0001'
    assert len(result.model_dump_json(by_alias=True).encode()) < MAX_RESPONSE_BYTES

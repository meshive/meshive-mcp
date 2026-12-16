"""References to saved values ("{{secret:NAME}}", "{{hf_token:ID}}") name a value without being it: they are shown
where a secret value is hidden, and everything else stays hidden."""
import pytest
from meshive.models import Task, TemplateEnv

from meshive_mcp import oauth, secret_refs
from meshive_mcp.serialize import to_dict

REFS = ["{{secret:WANDB_API_KEY}}", "  {{ secret : WANDB_API_KEY }}  ", "{{hf_token:12}}"]
NOT_REFS = ["{{hf_token:012}}", "{{secret:my-key}}", "{{Secret:X}}", "prefix {{secret:X}}", "{{user}}", "hf_x", "",
            None, "***"]


@pytest.mark.parametrize("fallback", [False, True])
def test_the_rule_with_and_without_the_sdk_helper(monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(secret_refs, "_sdk_is_secret_ref", None)
    assert all(secret_refs.is_secret_ref(v) for v in REFS)
    assert not any(secret_refs.is_secret_ref(v) for v in NOT_REFS)


def test_a_template_secret_shows_its_reference_but_never_a_value():
    ref = to_dict(TemplateEnv.from_dict({"key": "WANDB_API_KEY", "value": "{{secret:WANDB_API_KEY}}",
                                         "isSecret": True,
                                         "secretRef": {"kind": "secret", "name": "WANDB_API_KEY", "missing": False}}))
    assert ref["value"] == "{{secret:WANDB_API_KEY}}" and ref["value_set"] is True
    assert ref["secret_ref"] == {"kind": "secret", "name": "WANDB_API_KEY", "missing": False}
    plain = to_dict(TemplateEnv(key="TOKEN", value="hf_should_not_show", secret=True))
    assert plain["value"] is None


def test_a_task_keeps_its_references_and_drops_secret_values():
    task = Task.from_dict({"id": "task_1", "name": "t", "status": "queued",
                           "env": {"WANDB_API_KEY": "{{secret:WANDB_API_KEY}}", "TOKEN": "***", "PLAIN": "1",
                                   "TYPED": "typed-secret"},
                           "secretEnvKeys": ["WANDB_API_KEY", "TOKEN", "TYPED"]})
    assert to_dict(task)["env"] == {"WANDB_API_KEY": "{{secret:WANDB_API_KEY}}", "PLAIN": "1"}


def test_oauth_results_keep_references_and_redact_values():
    result = {"envs": [{"key": "A", "value": "{{secret:WANDB_API_KEY}}", "isSecret": True},
                       {"key": "B", "value": "typed-secret", "isSecret": True},
                       {"key": "C", "value": "{{secret:not-a-name}}", "is_secret": True}]}
    cleaned = oauth.public_result(result)
    assert [e["value"] for e in cleaned["envs"]] == ["{{secret:WANDB_API_KEY}}", "[redacted]", "[redacted]"]


def test_oauth_keeps_a_reference_under_a_secret_looking_name():
    """A task env key like API_KEY is redacted by name; its value is a reference, a name, so it stays, together with
    what it points at. A plain value under the same name is still redacted."""
    result = {"env": {"API_KEY": "{{secret:API_KEY}}", "PASSWORD": "hunter2", "ACCESS_TOKEN": "{{hf_token:3}}"},
              "env_secret_refs": {"API_KEY": {"kind": "secret", "name": "API_KEY", "missing": False}}}
    cleaned = oauth.public_result(result)
    assert cleaned["env"] == {"API_KEY": "{{secret:API_KEY}}", "PASSWORD": "[redacted]",
                              "ACCESS_TOKEN": "{{hf_token:3}}"}
    assert cleaned["env_secret_refs"]["API_KEY"] == {"kind": "secret", "name": "API_KEY", "missing": False}

import json
from types import SimpleNamespace as Obj
import pytest

from aegis_mesh.agents.bedrock import Bedrock
from aegis_mesh.orchestration.tasks import run_task
from aegis_mesh.schemas.tasks import Input, Halt


def reply(name, args):
    call = Obj(function=Obj(name=name, arguments=json.dumps(args)))
    return Obj(
        usage=Obj(prompt_tokens=32, completion_tokens=12),
        choices=[Obj(message=Obj(tool_calls=[call]))],
    )


def test_gate():
    with pytest.raises(Halt, match="billing_not_authorized"):
        Bedrock("us.amazon.nova-lite-v1:0", "us-east-1")


def test_tools_and_memory():
    calls = []
    answers = iter(
        [
            reply(
                "submit_plan",
                {
                    "steps": [
                        {"agent": "execution", "instruction": "read"},
                        {"agent": "analysis", "instruction": "summarize"},
                    ]
                },
            ),
            reply("json_field", {"key": "items", "source": "input"}),
            reply("integer_stats", {"source": "previous"}),
        ]
    )

    def transport(**kw):
        calls.append(kw)
        return next(answers)

    gateway = Bedrock("us.amazon.nova-lite-v1:0", "us-east-1", transport=transport)
    rows = []
    result = run_task(
        Input(goal="summarize items", document=json.dumps(dict(items=list(range(10))))),
        gateway=gateway,
        sink=rows.append,
    )
    assert result.model_calls == 3 and result.observations[-1].result["total"] == 45
    assert (
        json.loads(calls[2]["messages"][1]["content"])["observations"][0]["tool"]
        == "json_field"
    )
    assert sum(e.get("prompt_tokens", 0) for e in rows) == 96
    assert all(c["num_retries"] == 0 and c["max_tokens"] == 512 for c in calls)


@pytest.mark.parametrize(
    "invalid,code",
    [
        ("shell", "permission_denied"),
        ("decline", "unsupported_task"),
        ("submit_plan", "invalid_plan"),
    ],
)
def test_reject(invalid, code):
    gateway = Bedrock(
        "us.amazon.nova-lite-v1:0",
        "us-east-1",
        transport=lambda **_: reply(invalid, {}),
    )
    with pytest.raises(Halt, match=code):
        run_task(Input(goal="inspect", document="private"), gateway=gateway)

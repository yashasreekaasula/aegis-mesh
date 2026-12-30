import json
import pytest
from aegis_mesh.schemas.tasks import Action, Halt
from aegis_mesh.tools.registry import execute


def test_aggregates():
    for n in range(1, 31):
        result = execute(
            "analysis", Action(tool="integer_stats"), json.dumps(list(range(n)))
        )
        assert result["total"] == n * (n - 1) // 2


@pytest.mark.parametrize(
    "role,tool",
    [("analysis", "json_field"), ("execution", "shell"), (None, "text_stats")],
)
def test_restricted(role, tool):
    with pytest.raises(Halt, match="permission_denied"):
        execute(role, Action(tool=tool), "{}")


@pytest.mark.parametrize("text", ["[]", "[true]", "[1.1]", "[NaN]", "[1000000000001]"])
def test_invalid_numbers(text):
    with pytest.raises(Halt, match="invalid_tool_input"):
        execute("analysis", Action(tool="integer_stats"), text)

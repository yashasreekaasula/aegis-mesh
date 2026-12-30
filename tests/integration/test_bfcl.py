import os
import pytest
from aegis_mesh.evaluation.bfcl import FEATURES, collect, propose


def test_no_answer_in_features():
    assert set(FEATURES).isdisjoint(
        {"failed", "second_failed", "group", "task_id", "partition", "target"}
    )
    from aegis_mesh.tools.registry import REGISTRY

    names = [{"name": n} for n in REGISTRY]
    for name in REGISTRY:
        predicted, features = propose(name, names)
        assert predicted == name
        assert set(features) == set(FEATURES)


def test_unknown_wheel_rejected(tmp_path):
    fake = tmp_path / "source.whl"
    fake.write_bytes(b"")
    with pytest.raises(ValueError, match="untouched"):
        collect(fake)


@pytest.mark.skipif(
    not os.getenv("BFCL_WHEEL"), reason="needs pinned public wheel and research extra"
)
def test_isolation():
    import pandas as pd
    from aegis_mesh.risk.study import split

    rows = collect(os.environ["BFCL_WHEEL"])
    a, b, c = split(pd.DataFrame(rows))
    assert [len(x) for x in (a, b, c)] == [890, 161, 200]
    for left, right in [(a, b), (a, c), (b, c)]:
        assert set(left.group).isdisjoint(right.group)
        assert set(left.task_id).isdisjoint(right.task_id)
    assert all(r["failed"] in (0, 1) and r["second_failed"] in (0, 1) for r in rows)

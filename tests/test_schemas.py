from datetime import date

from labbench.config import alias_map, preset
from labbench.schemas import Knobs, PrivateTask, Referents


def test_presets_load():
    for name in ("easy", "medium", "hard"):
        assert isinstance(preset(name), Knobs)


def test_alias_map():
    a = alias_map()
    assert a["ldl"] == "LDL cholesterol"
    assert a["ldl cholesterol"] == "LDL cholesterol"
    assert a["hb"] == "Hemoglobin"


def test_private_task_roundtrip():
    t = PrivateTask(
        task_id="t1",
        record_id="r1",
        seed=1,
        qtype="value_lookup",
        level=1,
        answer={"value": 162, "unit": "mg/dL"},
        referents=Referents(tests=["LDL cholesterol"], dates=[date(2025, 3, 14)]),
        evidence_cells=["ldl|2025-03-14|value"],
        knobs=Knobs(),
    )
    assert PrivateTask.model_validate_json(t.model_dump_json()) == t

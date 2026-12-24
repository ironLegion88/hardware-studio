import json
from pathlib import Path


def test_pose_schema_stub_matches_joint_record():
    schema = json.loads((Path(__file__).parents[1] / "docs/poses.schema.json").read_text())
    fixture = {
        "joints": [{"id": "arm", "parts": ["outer arm"], "type": "revolute", "pivot_mm": [0, 0, 0],
                    "axis": [0, 1, 0], "range_deg": [0, 90]}],
        "poses": {"closed": {"arm": 0}, "open": {"arm": 90}},
    }
    assert set(fixture) == set(schema["required"])
    joint = fixture["joints"][0]
    joint_schema = schema["properties"]["joints"]["items"]
    assert set(joint) == set(joint_schema["required"])
    assert joint["type"] == joint_schema["properties"]["type"]["const"]
    vector = schema["$defs"]["vector"]
    assert vector["minItems"] == vector["maxItems"] == len(joint["axis"]) == len(joint["pivot_mm"])
    assert schema["properties"]["poses"]["additionalProperties"]["additionalProperties"]["type"] == "number"

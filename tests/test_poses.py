import json
import math
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator, ValidationError
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Pnt, gp_Trsf
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFDoc import XCAFDoc_DocumentTool

from studio import poses, registration
from studio.config import load_config
from studio.interference import check, moved
from studio.pipeline import Tools, pose
from studio.poses import (
    PoseModel,
    aligned_link,
    fit_model,
    merge_catalogue,
    rotate_about,
)
from studio.records import read_json
from studio.registration import IDENTITY, apply, register, rigid
from studio.sequence import driver_value, interference_values
from studio.step import read_shapes


def box(x, y, z, width, length, height):
    return BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), width, length, height).Shape()


def bake(shape, matrix):
    transform = gp_Trsf()
    transform.SetValues(*matrix[:3].ravel())
    return BRepBuilderAPI_Transform(shape, transform, True).Shape()


def save_step(path, products):
    doc = TDocStd_Document(TCollection_ExtendedString("fixture"))
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    for name, shape in products.items():
        label = shapes.AddShape(shape, False)
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))
    writer = STEPCAFControl_Writer()
    assert writer.Transfer(doc, STEPControl_AsIs)
    assert writer.Write(str(path)) == IFSelect_RetDone


def toy(root):
    root.mkdir(parents=True, exist_ok=True)
    z_axis = (0, 0, 1)
    a, b = np.array([[58, 0, 3], [22, 0, 3]])
    products = {
        "Base": box(-12, -36, -8, 80, 62, 6),
        "Arm": box(-3, -4, 0, 29, 8, 2.8),
        "Slider": box(52, -5, 0, 13, 10, 4),
        "Link": box(20, -2, 4, 40, 4, 2),
        "Slider pin": BRepPrimAPI_MakeCylinder(1.4, 6).Shape(),
        "Pivot pin": BRepPrimAPI_MakeCylinder(1.0, 6).Shape(),
    }
    for name, point in [("Slider pin", a), ("Pivot pin", b)]:
        products[name] = bake(products[name], rigid(np.eye(3), point - [0, 0, 3]))
    arm = rotate_about(z_axis, [0, 0, 0], 47)
    end = apply(arm, b)
    start = np.array([end[0] + math.sqrt(36**2 - end[1]**2), 0, 3])
    transforms = {
        "Base": IDENTITY, "Arm": arm, "Pivot pin": arm,
        "Slider": rigid(np.eye(3), start - a), "Slider pin": rigid(np.eye(3), start - a),
        "Link": aligned_link(a, b, start, end, z_axis),
    }
    save_step(root / "flat.step", products)
    save_step(root / "raised.step", {name: bake(shape, transforms[name]) for name, shape in products.items()})
    config = root / "studio.toml"
    config.write_text("""
project = "linkage"
looks = ["line-art"]
[poses]
flat = "flat.step"
raised = "raised.step"
[mechanism]
from = "flat"
to = "raised"
driver = "angle"
values = {flat = 0, raised = 47}
looks = ["line-art"]
frame_count = 11
[[mechanism.links]]
id = "coupler"
slider = "Slider"
rocker = "Arm"
pins = ["Slider pin", "Pivot pin"]
parts = ["Link"]
rocker_parts = ["Pivot pin"]
[cameras.hero]
position = [115, -120, 145]
target = [25, -3, 0]
ortho_mm = 107
size = [360, 240]
[render]
samples = 3
threads = 3
loop_width = 360
""", encoding="utf-8")
    return load_config(config)


@pytest.fixture
def linkage(tmp_path):
    return toy(tmp_path)


def test_fit_step_and_solve_linkage(linkage):
    model = fit_model(linkage)
    assert set(row["status"] for row in model.report.values()) == {"rigid"}
    assert max(row["endpoint_rms_mm"] for row in model.report.values()) < .001
    assert max(row["source_rms_mm"] for row in model.report.values()) < .001
    joints = {joint["id"]: joint for joint in model.catalogue["joints"]}
    rocker = joints["Arm"]
    assert np.allclose(np.abs(rocker["axis"]), [0, 0, 1], atol=1e-6)
    assert np.allclose(rocker["pivot_mm"], [0, 0, 0], atol=1e-6)
    link = joints["coupler"]
    a, b = np.array(link["points_mm"])
    for value in np.linspace(0, 47, 30):
        sample, _ = model.solve(value)
        start = apply(sample["Slider"], a)
        end = apply(sample["Arm"], b)
        assert abs(np.linalg.norm(start - end) - 36) < .01
        np.testing.assert_allclose(apply(sample["Link"], [a, b]), [start, end], atol=.01)
    schema = json.loads((Path(__file__).parents[1] / "docs/poses.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    validator.check_schema(schema)
    validator.validate(model.catalogue)
    validator.validate({"joints": [rocker], "poses": {"flat": {"Arm": 0}}})
    rocker.pop("pivot_mm")
    with pytest.raises(ValidationError):
        validator.validate(model.catalogue)


def test_fit_step_is_stable_under_landmark_perturbations(linkage, monkeypatch):
    products = {label: read_shapes(linkage.path(path)) for label, path in linkage.settings["poses"].items()}
    clouds = {shape: registration.landmarks(shape) for parts in products.values() for _, _, shape, _ in parts}
    sign_patterns = tuple(registration.product((-1, 1), repeat=3))
    path = linkage.path("poses.json")
    a, b = np.array([[58, 0, 3], [22, 0, 3]])

    # Exercise the known closure failure first, then a wider sweep.
    for seed in (11, *range(11), *range(12, 200)):
        rng = np.random.default_rng(seed)
        scale = 10.0 ** (-9 + seed % 4)
        perturbed = {shape: cloud[rng.permutation(len(cloud))] + rng.uniform(-scale, scale, cloud.shape)
                     for shape, cloud in clouds.items()}
        shuffled = {label: [parts[i] for i in rng.permutation(len(parts))] for label, parts in products.items()}
        patterns = [sign_patterns[i] for i in rng.permutation(len(sign_patterns))]
        monkeypatch.setattr(registration, "product", lambda *args, **kwargs: iter(patterns))
        monkeypatch.setattr(registration, "landmarks", perturbed.__getitem__)
        monkeypatch.setattr(poses, "landmarks", perturbed.__getitem__)
        monkeypatch.setattr(poses, "read_shapes", lambda path: shuffled[path.stem])
        path.unlink(missing_ok=True)
        try:
            model = fit_model(linkage)
        except ValueError as error:
            pytest.fail(f"seed={seed}, landmark perturbation up to {scale:g} mm: {error}", pytrace=False)

        joints = {joint["id"]: joint for joint in model.catalogue["joints"]}
        assert {name: (joint["type"], sorted(joint["parts"])) for name, joint in joints.items()} == {
            "Arm": ("revolute", ["Arm", "Pivot pin"]),
            "Slider": ("prismatic", ["Slider", "Slider pin"]),
            "coupler": ("link", ["Link"]),
        }, f"seed={seed}"
        link = joints["coupler"]
        assert (link["slider"], link["rocker"], link["branch"]) == ("Slider", "Arm", 0), f"seed={seed}"
        np.testing.assert_allclose(joints["Arm"]["axis"], [0, 0, 1], atol=1e-5, rtol=0)
        np.testing.assert_allclose(joints["Arm"]["range_deg"], [0, 47], atol=1e-5, rtol=0)
        np.testing.assert_allclose(joints["Slider"]["axis"], [-1, 0, 0], atol=1e-5, rtol=0)
        np.testing.assert_allclose(link["axis"], joints["Arm"]["axis"], atol=1e-5, rtol=0)
        assert max(row["endpoint_rms_mm"] for row in model.report.values()) < 1e-5, f"seed={seed}"
        np.testing.assert_allclose(link["points_mm"], [a, b], atol=1e-5, rtol=0)
        for value in (0, 23.5, 47):
            transforms, travel = model.solve(value)
            arm = rotate_about([0, 0, 1], [0, 0, 0], value)
            end = apply(arm, b)
            start = np.array([end[0] + math.sqrt(36**2 - end[1]**2), 0, 3])
            np.testing.assert_allclose(transforms["Arm"], arm, atol=1e-5, rtol=0, err_msg=f"seed={seed}")
            np.testing.assert_allclose(travel["Slider"], a[0] - start[0], atol=1e-5, rtol=0)
            np.testing.assert_allclose(apply(transforms["Link"], [a, b]), [start, end], atol=1e-5, rtol=0)


def test_changed_missing_and_added_parts():
    source = {"resized": box(0, 0, 0, 1, 2, 3), "missing": box(0, 0, 0, 1, 1, 1)}
    target = {"resized": box(0, 0, 0, 2, 2, 3), "added": box(0, 0, 0, 1, 1, 1)}
    matrices, report = register(source, target)
    assert not matrices
    assert {name: row["status"] for name, row in report.items()} == {
        "resized": "shape-mismatch", "missing": "source-only", "added": "target-only",
    }


def test_merge_preserves_edit_and_refreshes_unedited_fields(tmp_path):
    path = tmp_path / "poses.json"
    guessed = {"id": "arm", "fit": True, "axis": [1, 0, 0], "range_deg": [0, 47]}
    merge_catalogue(path, {"joints": [guessed]})
    data = read_json(path)
    data["joints"][0]["axis"] = [0, 0, 1]
    path.write_text(json.dumps(data))
    changed = guessed | {"axis": [0, 1, 0], "range_deg": [0, 43]}
    result = merge_catalogue(path, {"joints": [changed]})
    assert result["joints"][0] == changed | {"axis": [0, 0, 1]}


def test_interference_reports_forced_overlap():
    source = {"slide": box(0, 0, 0, 2, 2, 2), "fixed": box(5, 0, 0, 2, 2, 2)}
    target = source | {"slide": moved(source["slide"], rigid(np.eye(3), [10, 0, 0]))}
    model = PoseModel({
        "driver": {"range": [0, 1]},
        "joints": [{"id": "slide", "parts": ["slide"], "type": "prismatic", "axis": [1, 0, 0],
                    "range_mm": [0, 10]}],
    }, source, target, {})
    result = check(model, [0, .5, 1])
    assert not result["mates"]
    assert not result["frames"][0]["contacts"]
    assert result["frames"][1]["contacts"] == [
        {"parts": ["slide", "fixed"], "gap_mm": 0, "status": "overlap", "overlap_mm3": pytest.approx(8)},
    ]
    assert not result["frames"][2]["contacts"]


def test_endpoint_overlap_is_not_a_mate():
    source = {"slide": box(0, 0, 0, 4, 4, 4), "fixed": box(2, 0, 0, 4, 4, 4)}
    target = source | {"slide": moved(source["slide"], rigid(np.eye(3), [1, 0, 0]))}
    model = PoseModel({
        "driver": {"range": [0, 1]},
        "joints": [{"id": "slide", "parts": ["slide"], "type": "prismatic", "axis": [1, 0, 0],
                    "range_mm": [0, 1]}],
    }, source, target, {})
    result = check(model, [0, 1])
    assert not result["mates"]
    assert result["frames"][0]["contacts"][0]["overlap_mm3"] == pytest.approx(32)
    assert result["frames"][1]["contacts"][0]["overlap_mm3"] == pytest.approx(48)


def test_interference_includes_rendered_driver_samples():
    driver = {"range": [0, 90]}
    settings = {"frame_count": 5, "interference_count": 4}
    values = interference_values(driver, settings)
    assert 30 in values and 60 in values
    assert driver_value(.25, driver, {}) in values
    assert values[0] == 0 and values[-1] == 90


@pytest.mark.blender
def test_pose_blender(linkage):
    tools = Tools()
    if not tools.find("blender", required=False):
        pytest.skip("Blender unavailable")
    pose(linkage, tools)
    directory = linkage.output / "renders"
    frames = read_json(directory / "transform-line-art" / "anchors.json")["frames"]
    assert frames[0]["driver"] == 0 and frames[-1]["driver"] == 47
    assert frames[0]["anchors"]["Slider"]["point"] != frames[-1]["anchors"]["Slider"]["point"]
    assert (directory / "transform-line-art.gif").stat().st_size > 0

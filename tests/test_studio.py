import hashlib
import json
import struct
from dataclasses import replace

import DracoPy
import pytest
from PIL import Image

from studio.config import load_config
from studio.motion import image_point, motion_steps, offsets
from studio.pipeline import Tools, build, glb, kicad
from studio.records import (
    item,
    make_bom,
    merge_parts,
    origin_fields,
    read_json,
    unique_names,
    update_manifest,
)
from studio.step import read_step


def test_config_resolves_paths(example):
    assert example.step == example.root / "example.step"
    assert example.explode == example.root / "cad/explode.json"
    assert example.output == example.root / "media"
    path = example.root / "studio.toml"
    path.write_text(path.read_text().replace('project = "example"', 'project = "../example"'))
    with pytest.raises(ValueError, match="file-safe"):
        load_config(path)


def test_merge_keeps_human_fields(example):
    path = example.parts
    first = merge_parts(path, example.assembly, [("Block", "Envelope")], {})
    first["parts"][0].update(name="Custom Block", origin="bought", origin_guess=False, notes="Checked")
    path.write_text(json.dumps(first), encoding="utf-8")
    record = merge_parts(path, example.assembly, [("Block", "Changed"), ("add", "Added")], {})
    assert record["parts"][0] == first["parts"][0]
    assert record["parts"][1]["origin_guess"]


@pytest.mark.parametrize(("name", "origin"), [
    ("KO-3", "placeholder"), ("HQ 9x5 prop (swept disc)", "placeholder"),
    ("DIN 912", "bought"), ("ISO 4762", "bought"), ("Wheel bearing 608", "bought"),
    ("RadioMaster RP3", "bought"), ("HQ prop", "bought"), ("Bearing carrier bracket", "adapted"),
])
def test_origin_guess(name, origin):
    source = {"name": "Upstream"}
    fields = origin_fields(name, {"default": "adapted", "adapted_from": source})
    assert fields == {"origin": origin, "origin_guess": True,
                      **({"adapted_from": source} if origin == "adapted" else {})}


def test_stable_names():
    assert list(unique_names(["A", "A", "A~2", "", "unnamed~1", ""])) == [
        "A", "A~3", "A~2", "unnamed~2", "unnamed~1", "unnamed~3",
    ]


def test_step_to_draco(example):
    meshes, report = read_step(example.step)
    assert [mesh.id for mesh in meshes] == ["Block", "ISO 4762 M3x8", "ISO 4762 M3x8~2"]
    assert report["duplicate_names"] == {"ISO 4762 M3x8": 2}
    assert meshes[0].primitives[0][0] == pytest.approx((.9, .2, .1), abs=1e-5)
    path = example.root / glb(example, meshes, report)[0]["path"]
    content = path.read_bytes()
    size = struct.unpack_from("<I", content, 12)[0]
    doc = json.loads(content[20:20 + size])
    assert [node["name"] for node in doc["nodes"]] == [mesh.id for mesh in meshes]
    ext = doc["meshes"][0]["primitives"][0]["extensions"]["KHR_draco_mesh_compression"]
    view = doc["bufferViews"][ext["bufferView"]]
    start = 28 + size + view["byteOffset"]
    decoded = DracoPy.decode(content[start:start + view["byteLength"]])
    assert decoded.points.max(axis=0).tolist() == pytest.approx([.012, .005, 0], abs=1e-6)
    assert len(decoded.faces) == 12


def test_motion_projection(example):
    steps = motion_steps(read_json(example.explode), {"Block"}, example.assembly, {})
    assert offsets(steps, 0)["Block"] == [0, 0, 0]
    assert offsets(steps, 1)["Block"] == [0, 0, 20]
    assert 0 < offsets(steps, .09)["Block"][2] < 20
    assert image_point(.25, .75, 800, 400) == [200, 100]


def test_bom_groups_standard_fasteners():
    parts = [
        {"name": "One ISO 4762 M3x8 (pulley)", "origin": "bought", "qty": 2},
        {"name": "Two ISO 4762 M3x8 (clamp)", "origin": "bought", "qty": 4},
        {"name": "Pulley | mount", "origin": "adapted", "qty": 1, "adapted_from": {"name": "Source"}},
    ]
    text = make_bom(parts)
    assert "| 6 | ISO 4762 M3X8 | bought |" in text
    assert "| Pulley \\| mount | adapted | Source |" in text


def test_manifest_refresh(example):
    example.output.mkdir()
    path = example.output / "still.png"
    path.write_bytes(b"first")
    record = item(example, path, "render", "First caption", "CAD")
    update_manifest(example, [record])
    path.write_bytes(b"updated")
    update_manifest(example, [item(example, path, "render", "Regenerated", "CAD")])
    saved = read_json(example.manifest)["items"][0]
    assert saved["path"] == "media/still.png"
    assert saved["caption"] == "First caption"
    assert saved["bytes"] == 7
    assert saved["sha256"] == hashlib.sha256(b"updated").hexdigest()


@pytest.mark.blender
def test_blender_build(example):
    tools = Tools()
    if not tools.find("blender", required=False):
        pytest.skip("Blender unavailable")
    example.settings["render"]["sketch_labels"] = ["Block"]
    build(example, tools)
    renders = example.output / "renders"
    records = read_json(renders / "explode-anchors.json")["frames"]
    points = [r["anchors"]["Block"]["point"] for r in records]
    pencil = Image.open(renders / "sketch.png")
    assert pencil.width > 180
    assert "ISO 4762 M3x8" not in (renders / "sketch.svg").read_text(encoding="utf-8")
    assert "ISO 4762 M3x8" in (renders / "sketch-detail.svg").read_text(encoding="utf-8")
    assert points[0][1] > points[-1][1]
    assert (renders / "explode-rest.png").read_bytes() == (renders / "explode-frames/001.png").read_bytes()
    loop = Image.open(renders / "explode.gif")
    assert loop.n_frames >= 3
    assert (renders / "explode.mp4").stat().st_size > 0


@pytest.mark.kicad
def test_kicad_board(example, board):
    tools = Tools()
    if not tools.find("kicad", required=False):
        pytest.skip("KiCad CLI unavailable")
    items = kicad(replace(example, boards=(board,)), tools)
    assert len(items) == 4
    for record in items:
        path = example.root / record["path"]
        if path.suffix == ".png":
            with Image.open(path) as render:
                # KiCad crops transparent render margins to the content bounds.
                assert 1 < render.width <= 900 and 1 < render.height <= 680
                assert render.convert("RGBA").getchannel("A").getbbox() is not None
        else:
            assert path.read_bytes()[:4] == b"glTF"

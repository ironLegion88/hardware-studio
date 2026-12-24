from pathlib import Path

import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_AsIs
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

from studio.config import load_config
from studio.records import write_json


@pytest.fixture
def example(tmp_path):
    doc = TDocStd_Document(TCollection_ExtendedString("fixture"))
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    for index, name in enumerate(("Block", "ISO 4762 M3x8", "ISO 4762 M3x8")):
        shape = BRepPrimAPI_MakeBox(gp_Pnt(index * 15.0, 0, 0), 12, 8, 5).Shape()
        label = shapes.AddShape(shape, False)
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(name))
        colors.SetColor(label, Quantity_Color(.9, .2, .1, Quantity_TOC_RGB), XCAFDoc_ColorSurf)
    step = tmp_path / "example.step"
    writer = STEPCAFControl_Writer()
    assert writer.Transfer(doc, STEPControl_AsIs)
    assert writer.Write(str(step)) == IFSelect_RetDone
    path = tmp_path / "studio.toml"
    path.write_text(
        """project = "example"
looks = ["readme-light"]
explode = "cad/explode.json"
[sources]
step = "example.step"
[cameras.hero]
position = [85, -120, 60]
target = [20, 4, 2]
size = [180, 160]
[render]
samples = 2
frame_count = 3
explode_outlines = false
loop_width = 180
""", encoding="utf-8",
    )
    config = load_config(path)
    write_json(config.explode, {"assembly": "example", "steps": [
        {"label": "Release", "parts": ["Block"], "dir": [0, 0, 1], "distance_mm": 20},
    ]})
    return config


@pytest.fixture
def board(tmp_path):
    path = Path(tmp_path) / "fixture.kicad_pcb"
    path.write_text("""(kicad_pcb (version 20241229) (generator "fixture")
  (general (thickness 1.6))
  (paper "A4")
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (setup (pad_to_mask_clearance 0))
  (gr_rect (start 10 10) (end 32 26) (stroke (width 0.05) (type default))
    (fill none) (layer "Edge.Cuts"))
)
""", encoding="utf-8")
    return path

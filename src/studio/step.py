"""Read named STEP products and tessellate the surfaces in assembly coordinates."""

from collections import Counter
from dataclasses import dataclass

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

from .records import unique_names

DEFAULT_COLOR = (0.55, 0.58, 0.63)


@dataclass
class Mesh:
    id: str
    name: str
    primitives: list


def label_name(label):
    name = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), name):
        return name.Get().ToExtString().strip()
    return ""


def parts_in(shapes, colors, label, parent, inherited=None):
    location = parent.Multiplied(shapes.GetLocation_s(label))
    target = TDF_Label()
    if not shapes.GetReferredShape_s(label, target):
        target = label
    color = Quantity_Color()
    part_color = inherited
    for candidate in (label, target):
        if any(colors.GetColor_s(candidate, kind, color) for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen)):
            part_color = (color.Red(), color.Green(), color.Blue())
            break
    components = TDF_LabelSequence()
    if shapes.GetComponents_s(target, components) and components.Length():
        for i in range(1, components.Length() + 1):
            yield from parts_in(shapes, colors, components.Value(i), location, part_color)
    else:
        shape = shapes.GetShape_s(target)
        if not shape.IsNull():
            yield label_name(target), shape.Located(location), part_color or DEFAULT_COLOR


def triangulate(shape, deflection):
    BRepMesh_IncrementalMesh(shape, deflection, False, 0.3, True)
    vertices, normals, triangles = [], [], []
    faces = TopExp_Explorer(shape, TopAbs_FACE)
    while faces.More():
        face = TopoDS.Face_s(faces.Current())
        location = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, location)
        if mesh is not None:
            reversed_face = face.Orientation() == TopAbs_REVERSED
            BRepLib_ToolTriangulatedShape.ComputeNormals_s(face, mesh)
            transform = location.Transformation()
            offset = len(vertices) - 1
            for index in range(1, mesh.NbNodes() + 1):
                point = mesh.Node(index).Transformed(transform)
                normal = mesh.Normal(index).Transformed(transform)
                if reversed_face:
                    normal.Reverse()
                # STEP Z-up in millimetres to glTF Y-up in metres.
                vertices.append((point.X() / 1000, point.Z() / 1000, -point.Y() / 1000))
                normals.append((normal.X(), normal.Z(), -normal.Y()))
            for index in range(1, mesh.NbTriangles() + 1):
                a, b, c = mesh.Triangle(index).Get()
                triangles.append((a + offset, c + offset, b + offset) if reversed_face
                                 else (a + offset, b + offset, c + offset))
        faces.Next()
    return np.array(vertices, np.float32), np.array(normals, np.float32), np.array(triangles, np.uint32)


def read_shapes(path):
    doc = TDocStd_Document(TCollection_ExtendedString("studio"))
    reader = STEPCAFControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.Transfer(doc):
        raise ValueError(f"cannot read STEP: {path}")
    shapes = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colors = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    roots = TDF_LabelSequence()
    shapes.GetFreeShapes(roots)
    parts = [
        part for i in range(1, roots.Length() + 1)
        for part in parts_in(shapes, colors, roots.Value(i), TopLoc_Location())
    ]
    return [(id_, name, shape, color) for id_, (name, shape, color) in
            zip(unique_names([part[0] for part in parts]), parts, strict=True)]


def read_step(path, deflection=0.12, *, products=None):
    if deflection <= 0:
        raise ValueError("meshing deflection must be positive")
    parts = read_shapes(path) if products is None else products
    names = [name for _, name, _, _ in parts]
    skipped = []
    meshes = []
    for id_, name, shape, color in parts:
        vertices, normals, triangles = triangulate(shape, deflection)
        if not triangles.size:
            skipped.append(id_)
            continue
        meshes.append(Mesh(id_, name, [(color, vertices, normals, triangles)]))
    if not meshes:
        raise ValueError("STEP has no triangulated products")
    report = {
        "products": len(parts),
        "meshes": len(meshes),
        "missing_names": [mesh.id for mesh in meshes if not mesh.name],
        "duplicate_names": {n: count for n, count in Counter(names).items() if n and count > 1},
        "skipped_no_faces": skipped,
    }
    return meshes, report

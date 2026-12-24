"""Make purchased-part meshes from dimensions and primitive Blender geometry."""

import math

import bpy

from .layouts import glyph_s3, hw465a, msp2807

LAYOUTS = {"msp2807": msp2807, "hw465a": hw465a, "glyph-s3": glyph_s3}


def make_part(kind, name, origin_mm, parameters, materials):
    """Create a Blender mesh object at the PCB's minimum XY and back-face Z."""
    features, objects = [], []

    def add(label, centre, size, finish, cylinder=None, holes=()):
        coords = [base + x for base, x in zip(origin_mm, centre, strict=True)]
        location = [value / 1000 for value in coords]
        world_holes = [
            (origin_mm[0] + x, origin_mm[1] + y, diameter) for x, y, diameter in holes
        ]
        features.append(
            {
                "name": label,
                "centre": coords,
                "size": size,
                "axis": cylinder,
                "holes": world_holes,
            }
        )
        if cylinder is None:
            bpy.ops.mesh.primitive_cube_add(size=1, location=location)
            obj = bpy.context.object
            obj.scale = [value / 1000 for value in size]
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        else:
            rotations = [(0, math.pi / 2, 0), (math.pi / 2, 0, 0), (0, 0, 0)]
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=48,
                radius=size[(cylinder + 1) % 3] / 2000,
                depth=size[cylinder] / 1000,
                location=location,
                rotation=rotations[cylinder],
            )
            obj = bpy.context.object
        obj.name = label
        obj.data.materials.append(materials[finish])
        for x, y, diameter in world_holes:
            bpy.ops.mesh.primitive_cylinder_add(
                vertices=48,
                radius=diameter / 2000,
                depth=(size[2] + 2) / 1000,
                location=(x / 1000, y / 1000, location[2]),
            )
            tool = bpy.context.object
            cut = obj.modifiers.new("Mounting hole", "BOOLEAN")
            cut.object = tool
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=cut.name)
            bpy.data.objects.remove(tool, do_unlink=True)
        objects.append(obj)

    LAYOUTS[kind](add, parameters)
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.join()
    result = bpy.context.object
    result.name = name
    return result, features

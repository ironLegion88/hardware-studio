"""Blender worker. Input geometry uses glTF axes, controls use STEP axes in mm."""

import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio.motion import image_point, offsets, smootherstep  # noqa: E402


def box(objects):
    points = [obj.matrix_world @ Vector(c) for obj in objects for c in obj.bound_box]
    return (Vector([min(p[i] for p in points) for i in range(3)]),
            Vector([max(p[i] for p in points) for i in range(3)]))


def srgb(color):
    rgb = [int(color.strip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + .055) / 1.055) ** 2.4 for x in rgb)


def material(name, color, finish):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    inputs = mat.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = (*srgb(color), 1)
    inputs["Roughness"].default_value = finish.get("roughness", .5)
    inputs["Specular IOR Level"].default_value = finish.get("specular", .5)
    inputs["Metallic"].default_value = finish.get("metallic", 0)
    inputs["Subsurface Weight"].default_value = finish.get("subsurface", 0)
    inputs["Subsurface Radius"].default_value = (1, .9, .8)
    inputs["Subsurface Scale"].default_value = .002
    inputs["Alpha"].default_value = finish.get("alpha", 1)
    if finish.get("grain") or finish.get("twill"):
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        coords = nodes.new("ShaderNodeTexCoord")
        texture = nodes.new("ShaderNodeTexNoise")
        texture.inputs["Scale"].default_value = 1550
        links.new(coords.outputs["Object"], texture.inputs["Vector"])
        height = texture.outputs["Fac"]
        if finish.get("twill"):
            # A fine diagonal band modulated by alternating crossing strands.
            weave = nodes.new("ShaderNodeTexWave")
            weave.bands_direction = "DIAGONAL"
            weave.inputs["Scale"].default_value = 360
            links.new(coords.outputs["Object"], weave.inputs["Vector"])
            multiply = nodes.new("ShaderNodeMath")
            multiply.operation = "MULTIPLY"
            links.new(weave.outputs["Fac"], multiply.inputs[0])
            links.new(height, multiply.inputs[1])
            height = multiply.outputs[0]
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = finish.get("grain", .18)
        bump.inputs["Distance"].default_value = .00025
        links.new(height, bump.inputs["Height"])
        links.new(bump.outputs[0], inputs["Normal"])
    return mat


def toon(name, fill, shade=None, rim=None):
    # Graphic bands from surface normals, shared by the drawing and the explode.
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emission = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emission.outputs[0], out.inputs["Surface"])
    emission.inputs[0].default_value = (*fill, 1)
    if shade is None:
        return mat

    def band(direction, cutoff, low, high):
        normal = nt.nodes.new("ShaderNodeNewGeometry")
        dot = nt.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = Vector(direction).normalized()
        nt.links.new(normal.outputs["Normal"], dot.inputs[0])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].color = (*low, 1)
        ramp.color_ramp.elements[1].position = cutoff
        ramp.color_ramp.elements[1].color = (*high, 1)
        nt.links.new(dot.outputs["Value"], ramp.inputs[0])
        return ramp.outputs["Color"]

    tone = band((-.45, -.55, .70), .18, shade, fill)
    if rim is not None:
        mix = nt.nodes.new("ShaderNodeMixRGB")
        nt.links.new(band((-1, .12, .1), .57, (0, 0, 0), (1, 1, 1)), mix.inputs[0])
        nt.links.new(tone, mix.inputs[1])
        mix.inputs[2].default_value = (*rim, 1)
        tone = mix.outputs[0]
    nt.links.new(tone, emission.inputs["Color"])
    return mat


def drawing(scene, objects, parts, look, outlines):
    face, side, rim, grey, muted, pale = map(srgb, look["colours"])
    mats = {
        "designed": toon("Designed", face, side, rim),
        "bought": toon("Bought", grey, muted),
        "adapted": toon("Adapted", side, grey, rim),
        "placeholder": toon("Placeholder", pale),
    }
    details = toon("Bought detail", muted, pale)
    def drawing_origin(name):
        part = parts[name]
        return part.get("drawing_origin", part["origin"]) if look.get("override_origins") else part["origin"]

    for name, obj in objects.items():
        kind = drawing_origin(name)
        if kind == "bought":
            for i, old in enumerate(obj.data.materials):
                obj.data.materials[i] = details if old and old.name in (
                    "polymer", "glass", "active", "metal-dark"
                ) else mats[kind]
        else:
            obj.data.materials.clear()
            obj.data.materials.append(mats[kind])
    scene.view_settings.view_transform = "Standard"
    scene.cycles.samples = look.get("samples", 4)
    if not outlines:
        return
    draw_edges(scene, objects, drawing_origin, look)


def draw_edges(scene, objects, origin, look):
    scene.render.use_freestyle = True
    layer = scene.view_layers[0]
    layer.use_freestyle = True
    fs = layer.freestyle_settings
    fs.crease_angle = math.radians(132)
    for lines in list(fs.linesets):
        fs.linesets.remove(lines)
    styles = []
    for kind, ink in zip(("designed", "bought", "adapted", "placeholder"), look["inks"], strict=True):
        group = [obj for name, obj in objects.items()
                 if origin(name) == kind and not obj.hide_render]
        if not group:
            continue
        coll = bpy.data.collections.new(kind)
        scene.collection.children.link(coll)
        for obj in group:
            coll.objects.link(obj)
        lineset = fs.linesets.new(kind)
        lineset.select_by_collection = True
        lineset.collection = coll
        lineset.select_silhouette = lineset.select_border = lineset.select_external_contour = True
        lineset.select_crease = kind != "placeholder"
        style = lineset.linestyle
        styles.append(style)
        style.color = srgb(ink)
        style.thickness = look["outline"]
        style.caps = "ROUND"
        if kind == "placeholder" and look.get("dashed_placeholders", True):
            style.use_dashed_line = True
            style.dash1, style.gap1 = 6, 4
    return styles


def lighting(scene, objects, parts, look, settings, span, centre):
    scene.cycles.samples = settings.get("samples", 16)
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = look["agx"]
    world = bpy.data.worlds.new("Studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (*look["world"], 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = look["fill"]
    scene.world = world
    for name, obj in objects.items():
        part = parts[name]
        finish = part.get("render_color")
        if finish or "petg, white" in part.get("material", "").lower():
            obj.data.materials.clear()
            obj.data.materials.append(material(name, finish or look["white"], part.get("render_material", {})))
    if "light_target" in settings:
        centre = Vector(settings["light_target"]) * .001
    scale = settings.get("light_scale", max(.02, span) / .22)
    for index, (kind, location, power, size, color) in enumerate(look["lights"]):
        key = f"Light {index + 1}"
        light = bpy.data.lights.new(key, kind)
        light.energy = power * scale**2
        light.color = color
        if kind == "AREA":
            light.size = size * scale
        else:
            light.shadow_soft_size = size * scale
            light.spot_size, light.spot_blend = math.radians(70), .6
        obj = bpy.data.objects.new(key, light)
        scene.collection.objects.link(obj)
        obj.location = centre + Vector(location) * scale
        obj.rotation_euler = (centre - obj.location).to_track_quat("-Z", "Y").to_euler()


def camera(scene, settings):
    data = bpy.data.cameras.new("Camera")
    cam = bpy.data.objects.new("Camera", data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    data.type = "PERSP" if settings.get("type") == "perspective" else "ORTHO"
    data.lens, data.sensor_fit = settings.get("focal_mm", 50), "HORIZONTAL"
    data.clip_start, data.clip_end = .00001, 10000
    cam.location = Vector(settings["position"]) * .001
    target = Vector(settings["target"]) * .001
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", settings.get("up_axis", "Y")).to_euler()
    scene.render.resolution_x, scene.render.resolution_y = settings.get("size", (800, 640))
    scene.render.resolution_percentage = 100
    return cam


def fit(scene, cam, objects, settings, t=None):
    matrix = cam.rotation_euler.to_matrix()
    right, up, back = [matrix.col[i] for i in range(3)]
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    u, v, depth = ([p.dot(axis) for p in points] for axis in (right, up, back))
    centre = right * (min(u) + max(u)) / 2 + up * (min(v) + max(v)) / 2
    width, height = scene.render.resolution_x, scene.render.resolution_y
    span = max(max(u) - min(u), (max(v) - min(v)) * width / height)
    scale = span * (1 + 2 * settings.get("margin", .10))
    if t is not None and settings.get("animated_fit"):
        scale *= 1.11 - .13 * min(t / .35, 1)
    if "ortho_mm" in settings and cam.data.type == "ORTHO":
        cam.data.ortho_scale = settings["ortho_mm"] * .001
        return
    cam.data.ortho_scale = scale
    distance = max(2, 2 * scale)
    if cam.data.type == "PERSP":
        distance = (max(depth) + scale * cam.data.lens / cam.data.sensor_width)
        centre += back * distance
        cam.location = centre
    else:
        cam.location = centre + back * distance


def projection(scene, cam, point):
    pos = world_to_camera_view(scene, cam, point)
    return image_point(pos.x, pos.y, scene.render.resolution_x, scene.render.resolution_y)


def visible_surface(objects):
    vertices, faces, owners = [], [], []
    for name, obj in objects.items():
        if obj.hide_render:
            continue
        start = len(vertices)
        world = obj.matrix_world
        vertices.extend(world @ vertex.co for vertex in obj.data.vertices)
        faces.extend(tuple(start + i for i in face.vertices) for face in obj.data.polygons)
        owners.extend([name] * len(obj.data.polygons))
    return BVHTree.FromPolygons(vertices, faces), owners


def search_surface(scene, cam, tree, owners, name, point, depth):
    width, height = scene.render.resolution_x, scene.render.resolution_y
    rotation = cam.rotation_euler.to_matrix()
    right, up, back = [rotation.col[i] for i in range(3)]
    per_pixel = (cam.data.ortho_scale if cam.data.type == "ORTHO"
                 else depth * cam.data.sensor_width / cam.data.lens) / width
    for radius in (0, 2, 4, 7, 12, 18, 26, 38, 54, 76, 94):
        steps = 1 if radius == 0 else 16
        for step in range(steps):
            angle = math.tau * step / steps
            px, py = point[0] + radius * math.cos(angle), point[1] + radius * math.sin(angle)
            if not (0 <= px < width and 0 <= py < height):
                continue
            delta = right * ((px - width / 2) * per_pixel) + up * ((height / 2 - py) * per_pixel)
            origin, direction = cam.location + delta, -back
            if cam.data.type == "PERSP":
                origin, direction = cam.location, (delta - back * depth).normalized()
            _, _, index, _ = tree.ray_cast(origin, direction)
            if index is not None and owners[index] == name:
                return [round(px, 3), round(py, 3)]
    return None


def anchors(scene, cam, objects, parts, time):
    result = {}
    tree, owners = visible_surface(objects)
    back = cam.rotation_euler.to_matrix().col[2]
    for name, obj in objects.items():
        if obj.hide_render:
            continue
        low, high = box([obj])
        ratio = parts[name].get("anchor", [.5, .5, .5])
        target = Vector([a + (b - a) * r for a, b, r in zip(low, high, ratio, strict=True)])
        point = projection(scene, cam, target)
        depth = max(.00001, (cam.location - target).dot(back))
        visible = None
        if time >= parts[name].get("anchor_visible_from", 0):
            visible = search_surface(scene, cam, tree, owners, name, point, depth)
        result[name] = {"point": visible or point, "exposed": visible is not None}
    return result


def dimensions(scene, cam, objects, specs):
    records = []
    for spec in specs:
        lo, hi = box([objects[name] for name in spec["parts"]])
        points = [Vector([lo[i] if side == 0 else hi[i] for i, side in enumerate(corner)])
                  for corner in spec["corners"]]
        delta = Vector(spec["offset_mm"]) * .001
        records.append({
            "axis": spec["axis"], "mm": spec.get("mm", (points[1] - points[0]).length * 1000),
            "origins": [projection(scene, cam, p) for p in points],
            "line": [projection(scene, cam, p + delta) for p in points],
        })
    return records


def main(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    path = job["model"]
    bpy.ops.import_scene.gltf(filepath=path)
    objects = {o.name: o for o in bpy.data.objects if o.type == "MESH"}
    parts = job["parts"]
    if objects.keys() != parts.keys():
        raise ValueError(f"model/metadata node mismatch: {objects.keys() ^ parts.keys()}")
    initial = {name: obj.matrix_world.copy() for name, obj in objects.items()}
    for name, obj in objects.items():
        obj.hide_render = name in job["hidden"]
    visible = [obj for obj in objects.values() if not obj.hide_render]
    if not visible:
        raise ValueError("no visible parts to render")
    scene = bpy.context.scene
    scene.render.threads_mode = "FIXED"
    scene.render.threads = job["settings"].get("threads", 4)
    scene.render.engine = "CYCLES"
    scene.render.film_transparent = True
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.file_format = "PNG"
    settings = job["settings"]
    look = job["look"]
    cam = camera(scene, job["camera"])
    framing = settings.get("explode_framing") if job["steps"] else None
    if framing:
        if "ortho_mm" not in job["camera"] or cam.data.type != "ORTHO":
            raise ValueError("explode_framing requires a fixed orthographic starting camera")
        camera_start = cam.location.copy()
        camera_delta = (Vector(framing["target"]) - Vector(job["camera"]["target"])) * .001
        scale_start = job["camera"]["ortho_mm"] * .001
        scale_delta = framing["ortho_mm"] * .001 - scale_start
    low, high = box(visible)
    ground = None
    staged_edges = []
    if look["type"] == "drawing":
        drawing(scene, objects, parts, look, job["outlines"])
    else:
        lighting(scene, objects, parts, look, settings, max(high - low), (low + high) / 2)
        if job["outlines"] and "edge_look" in job:
            staged_edges = draw_edges(scene, objects, lambda name: parts[name]["origin"], job["edge_look"])
        if "shadow_plane_mm" in settings or settings.get("shadow_at_bounds"):
            height = settings.get("shadow_plane_mm", 0)
            bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, height * .001))
            ground = bpy.context.object
            ground.is_shadow_catcher = True
    fit_objects = [obj for obj in visible if obj.name not in job["fit_ignore"]] or visible

    def stage(frame):
        moves = offsets(job["steps"], frame["t"], settings.get("explode_ease", "spring"))
        poses = frame.get("transforms", {})
        for name, obj in objects.items():
            basis = initial[name]
            if name in poses:
                transform = Matrix(poses[name])
                transform.translation *= .001
                basis = transform @ basis
            obj.matrix_world = basis
            obj.location += Vector(moves.get(name, (0, 0, 0))) * .001
        bpy.context.view_layer.update()
        if ground and settings.get("shadow_at_bounds"):
            ground.location.z = box(visible)[0].z - .001

    records = []
    if not job["camera"].get("animated_fit"):
        stage(max(job["frames"], key=lambda frame: frame["t"]))
        fit(scene, cam, fit_objects, job["camera"])
    for frame in job["frames"]:
        stage(frame)
        for style in staged_edges:
            style.alpha = smootherstep(frame["t"] / .35)
        if job["camera"].get("animated_fit"):
            fit(scene, cam, fit_objects, job["camera"], frame["t"])
        if framing:
            blend = smootherstep(frame["t"] / framing.get("duration", 1))
            cam.location = camera_start + blend * camera_delta
            cam.data.ortho_scale = scale_start + blend * scale_delta
        bpy.context.view_layer.update()
        if job["geometry"]:
            records.append({
                "t": frame["t"], "anchors": anchors(scene, cam, objects, parts, frame["t"]),
                "dimensions": dimensions(scene, cam, objects, settings.get("dimensions", [])),
            })
            if "driver" in frame:
                records[-1]["driver"] = frame["driver"]
        scene.render.filepath = frame["path"]
        bpy.ops.render.render(write_still=True)
    Path(job["records"]).write_text(json.dumps(records), encoding="utf-8")


if __name__ == "__main__":
    main(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8")))

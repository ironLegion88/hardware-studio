"""Fit endpoint bodies and solve planar two-point links driven by one scalar."""

import math
from dataclasses import dataclass

import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX
from OCP.TopoDS import TopoDS, TopoDS_Compound

from .records import read_json, write_json
from .registration import (
    IDENTITY,
    apply,
    landmarks,
    mapped,
    register,
    residual,
    rigid,
    solid_measure,
)
from .step import read_shapes


def unit(value):
    value = np.asarray(value)
    length = np.linalg.norm(value)
    if length < 1e-9:
        raise ValueError("expected a nonzero axis")
    return value / length


def turn(axis, angle):
    x, y, z = axis = unit(axis)
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * skew + (1 - math.cos(angle)) * (skew @ skew)


def rotate_about(axis, pivot, degrees):
    rotation = turn(axis, math.radians(degrees))
    pivot = np.asarray(pivot)
    return rigid(rotation, pivot - rotation @ pivot)


def joint_from_transform(matrix, *, tolerance=.05, body=None):
    rotation, delta = matrix[:3, :3], matrix[:3, 3]
    if np.allclose(rotation, np.eye(3), atol=1e-6):
        return {"type": "prismatic", "axis": unit(delta).tolist(), "range_mm": [0, float(np.linalg.norm(delta))]}
    _, _, vh = np.linalg.svd(rotation - np.eye(3))
    axis = vh[-1]
    # The null-space vector has arbitrary sign. Use the first dominant coordinate.
    dominant = np.flatnonzero(abs(axis) >= abs(axis).max() - 1e-8)[0]
    axis = axis if axis[dominant] > 0 else -axis
    skew = np.array([rotation[2, 1] - rotation[1, 2], rotation[0, 2] - rotation[2, 0],
                     rotation[1, 0] - rotation[0, 1]]) / 2
    angle = math.degrees(math.atan2(skew @ axis, (np.trace(rotation) - 1) / 2))
    drift = axis @ delta
    if abs(drift) > tolerance:
        raise ValueError(f"rotation of {body!r} includes axial translation: drift_mm={drift:.9g}, "
                         f"tolerance_mm={tolerance:g}, matrix={matrix.round(9).tolist()}; "
                         "configure a two-point link or review the CAD")
    # Constrain the pivot to the plane perpendicular to the axis through the origin.
    pivot = np.linalg.solve(np.eye(3) - rotation + np.outer(axis, axis), delta - drift * axis)
    return {"type": "revolute", "axis": axis.tolist(), "pivot_mm": pivot.tolist(), "range_deg": [0, angle]}


def aligned_link(a, b, start, end, axis):
    before, after = unit(b - a), unit(end - start)
    axis = unit(axis)
    if abs(axis @ (before - after)) > 1e-6:
        raise ValueError("two-point planar link leaves its hinge plane")
    rotation = turn(axis, math.atan2(axis @ np.cross(before, after), before @ after - (axis @ before)**2))
    return rigid(rotation, start - rotation @ a)


def slider_roots(point, direction, target, length):
    relative = np.asarray(target) - point
    along = relative @ direction
    separation = relative - along * direction
    radicand = length**2 - separation @ separation
    if radicand < -1e-8:
        raise ValueError(f"linkage cannot close: length_mm={length:.9g}, "
                         f"offset_mm={np.linalg.norm(separation):.9g}, radicand_mm2={radicand:.9g}")
    gap = math.sqrt(max(0, radicand))
    return np.array([along - gap, along + gap])


def merge_catalogue(path, generated):
    """Refresh previously generated fields. Keep edits and explicit locks."""
    old = read_json(path) if path.exists() else {}
    previous = {joint["id"]: joint for joint in old.get("fit_baseline", [])}
    current = {joint["id"]: joint for joint in old.get("joints", [])}
    merged = []
    for guess in generated["joints"]:
        id_ = guess["id"]
        existing = current.pop(id_, {})
        if existing.get("fit") is False:
            merged.append(existing)
            continue
        baseline = previous.get(id_, {})
        edits = {key: value for key, value in existing.items() if key not in baseline or value != baseline[key]}
        merged.append(guess | edits)
    for id_, existing in current.items():
        if existing != previous.get(id_):
            merged.append(existing)
    result = old | generated | {"joints": merged, "fit_baseline": generated["joints"]}
    write_json(path, result)
    return result


def boundary_points(shape):
    vertices = list(mapped(shape, TopAbs_VERTEX))
    return np.array([BRep_Tool.Pnt_s(TopoDS.Vertex_s(vertices[i])).Coord()
                     for i in np.linspace(0, len(vertices) - 1, min(64, len(vertices)), dtype=int)])


def boundary(shape):
    result = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(result)
    for face in mapped(shape, TopAbs_FACE):
        builder.Add(result, face)
    return result


def surface_residual(matrix, source, target):
    """Check against exact CAD surfaces when analytic seam landmarks changed."""
    distances = []
    for transform, a, b in [(matrix, source, target), (np.linalg.inv(matrix), target, source)]:
        skin = boundary(b)
        points = apply(transform, boundary_points(a))
        if not len(points):
            return math.inf
        errors = []
        for point in points:
            vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
            measure = BRepExtrema_DistShapeShape(vertex, skin)
            errors.append(measure.Value() if measure.IsDone() else math.inf)
        distances.append(np.sqrt(np.mean(np.square(errors))))
    return float(max(distances))


def link_attachments(links, source, target):
    """Pair named pin centres across endpoints to constrain their adjacent bodies."""
    pins = {}
    for link in links:
        for role, pin in zip(("slider", "rocker"), link["pins"], strict=True):
            if pin in target:
                pins.setdefault(link[role], set()).add(pin)
    return {part: tuple(np.array([solid_measure(shapes[pin])[1] for pin in sorted(names)])
                        for shapes in (source, target)) for part, names in pins.items()}


@dataclass
class PoseModel:
    catalogue: dict
    shapes: dict
    targets: dict
    report: dict

    def solve(self, value):
        driver = self.catalogue["driver"]
        low, high = driver["range"]
        fraction = (value - low) / (high - low)
        joints = {joint["id"]: joint for joint in self.catalogue["joints"]}
        transforms, travel = {}, {}
        for name, joint in joints.items():
            if joint["type"] == "revolute":
                start, stop = joint["range_deg"]
                transforms[name] = rotate_about(joint["axis"], joint["pivot_mm"], start + fraction * (stop - start))
        links = [joint for joint in joints.values() if joint["type"] == "link"]
        for link in links:
            slider = joints[link["slider"]]
            direction = unit(slider["axis"])
            a, b = np.asarray(link["points_mm"])
            rocker = transforms[link["rocker"]]
            end = apply(rocker, b)
            try:
                roots = slider_roots(a, direction, end, np.linalg.norm(b - a))
            except ValueError as error:
                raise ValueError(f"{link['id']} at driver value {value:g}: {error}; "
                                 f"slider={slider['id']!r}, rocker={link['rocker']!r}, "
                                 f"slider_axis={direction.tolist()}, rocker_matrix={rocker.round(9).tolist()}") from error
            amount = float(roots[link["branch"]])
            previous = travel.setdefault(slider["id"], amount)
            if abs(previous - amount) > .01:
                raise ValueError(f"{link['id']} disagrees on travel of {slider['id']} at {value:g}: "
                                 f"roots_mm={roots.tolist()}, selected_mm={amount:.9g}, "
                                 f"expected_mm={previous:.9g}, tolerance_mm=0.01")
        for name, joint in joints.items():
            if joint["type"] == "prismatic":
                start, stop = joint["range_mm"]
                amount = travel.setdefault(name, start + fraction * (stop - start))
                transforms[name] = rigid(np.eye(3), unit(joint["axis"]) * amount)
        for link in links:
            a, b = np.asarray(link["points_mm"])
            start = apply(transforms[link["slider"]], a)
            end = apply(transforms[link["rocker"]], b)
            transforms[link["id"]] = aligned_link(a, b, start, end, link["axis"])
        parts = {}
        for name, matrix in transforms.items():
            for part in joints[name]["parts"]:
                if part in parts or part not in self.shapes:
                    raise ValueError(f"joint references duplicate or unknown part {part}")
                parts[part] = matrix
        return parts, travel

    def at(self, pose):
        return self.solve(self.catalogue["driver"]["values"][pose])[0]


def fit_model(config, products=None):
    settings = config.settings["mechanism"]
    low, high = settings["from"], settings["to"]
    if low == high:
        raise ValueError("choose distinct source and target poses")
    from_parts = products if products is not None else read_shapes(config.path(config.settings["poses"][low]))
    to_parts = read_shapes(config.path(config.settings["poses"][high]))
    source, target = ({name: shape for name, _, shape, _ in parts} for parts in (from_parts, to_parts))
    tolerance = settings.get("tolerance_mm", .05)
    links = settings.get("links", [])
    matrices, report = register(source, target, tolerance, attachments=link_attachments(links, source, target))
    joints = {}
    bodies = {}
    for seed, matrix in sorted(matrices.items()):
        if np.allclose(matrix, IDENTITY, atol=1e-6):
            continue
        key = next((name for name, transform in joints.items()
                    if np.allclose(transform, matrix, rtol=0, atol=1e-4)), seed)
        joints.setdefault(key, matrix)
        bodies[seed] = key

    guesses = {name: {"id": name, "parts": [part for part, body in bodies.items() if body == name],
                      "fit": True} for name in joints}
    # Explicit attachment metadata resolves ambiguous symmetric pins and tells
    # the fitter which bodies take part in each closed loop.
    exclusions = set()
    for link in links:
        exclusions.update([*link["parts"], *link.get("slider_parts", []), *link.get("rocker_parts", [])])
    for guess in guesses.values():
        guess["parts"] = [part for part in guess["parts"] if part not in exclusions]
    guesses = {name: guess | joint_from_transform(joints[name], tolerance=tolerance, body=name)
               for name, guess in guesses.items() if guess["parts"]}
    for link in links:
        slider, rocker = bodies.get(link["slider"]), bodies.get(link["rocker"])
        if (guesses.get(slider, {}).get("type"), guesses.get(rocker, {}).get("type")) != ("prismatic", "revolute"):
            raise ValueError(
                f"expected moving prismatic slider and revolute rocker for {link['id']}: "
                f"slider={link['slider']!r} {report.get(link['slider'])}, "
                f"rocker={link['rocker']!r} {report.get(link['rocker'])}, tolerance_mm={tolerance:g}"
            )
        a, b = [solid_measure(source[name])[1] for name in link["pins"]]
        direction = unit(guesses[slider]["axis"])
        end = apply(joints[rocker], b)
        expected = joints[slider][:3, 3] @ direction
        roots = None
        try:
            roots = slider_roots(a, direction, end, np.linalg.norm(b - a))
            branch = int(np.argmin(abs(roots - expected)))
            if abs(roots[branch] - expected) > tolerance:
                raise ValueError("closest root is outside tolerance")
        except ValueError as error:
            raise ValueError(
                f"attachment points do not reproduce the target for {link['id']}: {error}; "
                f"slider={slider!r}, rocker={rocker!r}, roots_mm={None if roots is None else roots.tolist()}, "
                f"expected_mm={expected:.9g}, tolerance_mm={tolerance:g}, "
                f"slider_matrix={joints[slider].round(9).tolist()}, rocker_matrix={joints[rocker].round(9).tolist()}"
            ) from error
        guesses[slider]["parts"].extend(link.get("slider_parts", []))
        guesses[rocker]["parts"].extend(link.get("rocker_parts", []))
        guesses[link["id"]] = {"id": link["id"], "type": "link", "fit": True, "parts": link["parts"],
                               "points_mm": [a.tolist(), b.tolist()], "slider": slider, "rocker": rocker,
                               "axis": guesses[rocker]["axis"], "branch": branch}
    values = settings.get("values", {low: 0, high: 1})
    if set(values) != {low, high} or values[low] >= values[high]:
        raise ValueError("driver values must increase and match the selected pose names")
    driver = {"id": settings.get("driver", "progress"), "values": values, "range": [values[low], values[high]]}
    fitted = {"joints": list(guesses.values()), "driver": driver, "poses": {
        low: {name: 0 for name in guesses}, high: {
            name: joint.get("range_deg", joint.get("range_mm", [0, 1]))[-1] for name, joint in guesses.items()
        },
    }}
    model = PoseModel(fitted, source, target, report)
    endpoint = model.at(high)
    for part, matrix in matrices.items():
        if part not in endpoint and part not in exclusions and not np.allclose(matrix, IDENTITY, atol=1e-6):
            raise ValueError(f"no joint for moving part {part}")
    # A seam change can defeat landmark matching even with identical solids.
    # Resolve those parts against exact faces and the candidate body transforms.
    for name, record in report.items():
        if record["status"] != "shape-mismatch" or record["volume_delta_mm3"] > max(
                .001, abs(solid_measure(source[name])[0]) * 1e-5):
            continue
        a, b = (solid_measure(shapes[name])[1] for shapes in (source, target))
        options = [(None, endpoint[name])] if name in endpoint else [
            (joint, endpoint[joint["parts"][0]]) for joint in guesses.values()
        ] + [(None, IDENTITY)]
        for joint, matrix in options:
            if np.linalg.norm(apply(matrix, a) - b) > tolerance:
                continue
            error = surface_residual(matrix, source[name], target[name])
            if error <= tolerance:
                if joint is not None:
                    joint["parts"].append(name)
                record.update(status="rigid", rms_mm=error, endpoint_rms_mm=error, method="surface")
                break
    model.catalogue = merge_catalogue(config.path(settings.get("catalogue", "poses.json")), fitted)
    rest = model.at(low)
    endpoint = model.at(high)
    for name, record in report.items():
        if record["status"] == "rigid":
            matrix = endpoint.get(name, IDENTITY)
            a, b = (landmarks(shapes[name]) for shapes in (source, target))
            record["source_rms_mm"] = residual(rest[name], a, a) if name in rest else 0.0
            error = (math.inf if record.get("method") == "surface" else residual(matrix, a, b))
            if error > tolerance:
                error = surface_residual(matrix, source[name], target[name])
            if math.isfinite(error):
                record["endpoint_rms_mm"] = error
            else:
                record["status"] = "unresolved-endpoint"
    return model

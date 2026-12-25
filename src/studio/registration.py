"""Rigid fitting in STEP coordinates using tessellation-independent B-rep landmarks."""

from itertools import product

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX
from OCP.TopExp import TopExp
from OCP.TopoDS import TopoDS
from OCP.TopTools import TopTools_IndexedMapOfShape

IDENTITY = np.eye(4)
FIT_TIE_MM = 1e-5


def mapped(shape, kind):
    items = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, kind, items)
    return (items.FindKey(i) for i in range(1, items.Extent() + 1))


def landmarks(shape):
    points = [BRep_Tool.Pnt_s(TopoDS.Vertex_s(vertex)).Coord() for vertex in mapped(shape, TopAbs_VERTEX)]
    for face in mapped(shape, TopAbs_FACE):
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, props)
        if props.Mass() > 0:
            points.append(props.CentreOfMass().Coord())
    return np.array(points)


def solid_measure(shape):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass(), np.array(props.CentreOfMass().Coord())


def rigid(rotation, translation):
    matrix = IDENTITY.copy()
    matrix[:3, :3] = rotation
    matrix[:3, 3] = translation
    return matrix


def apply(matrix, points):
    return np.asarray(points) @ matrix[:3, :3].T + matrix[:3, 3]


def kabsch(source, target):
    a, b = source.mean(axis=0), target.mean(axis=0)
    left, _, right = np.linalg.svd((source - a).T @ (target - b))
    sign = np.sign(np.linalg.det(right.T @ left.T))
    rotation = right.T @ np.diag([1, 1, sign]) @ left.T
    return rigid(rotation, b - rotation @ a)


def nearest(source, target):
    distances = np.sum((source[:, None] - target[None, :]) ** 2, axis=2)
    indices = np.argmin(distances, axis=1)
    return indices, distances[np.arange(len(source)), indices]


def residual(matrix, source, target):
    transformed = apply(matrix, source)
    _, forward = nearest(transformed, target)
    _, reverse = nearest(target, transformed)
    return float(np.sqrt(max(forward.mean(), reverse.mean())))


def attachment_error(matrix, attachments):
    if attachments is None:
        return 0.0
    source, target = attachments
    return float(np.linalg.norm(apply(matrix, source) - target, axis=1).max())


def fit(source, target, tolerance, preferred=(), attachments=None):
    source = source[np.lexsort(source.T[::-1])]
    target = target[np.lexsort(target.T[::-1])]
    a, b = source.mean(axis=0), target.mean(axis=0)
    translation = rigid(np.eye(3), b - a)

    def score(matrix):
        return max(residual(matrix, source, target), attachment_error(matrix, attachments))

    for candidate in (*preferred, IDENTITY, translation):
        error = score(candidate)
        if error <= tolerance:
            return candidate, error
    _, _, pa = np.linalg.svd(source - a, full_matrices=len(source) < 3)
    _, _, pb = np.linalg.svd(target - b, full_matrices=len(target) < 3)
    seeds = [translation]
    for signs in product((-1, 1), repeat=3):
        rotation = pb.T @ np.diag(signs) @ pa
        if np.linalg.det(rotation) > 0:
            seeds.append(rigid(rotation, b - rotation @ a))
    candidates = [(seed, score(seed)) for seed in seeds]
    error = min(value for _, value in candidates)
    if error > tolerance:
        for seed in seeds:
            for _ in range(12):
                indices, _ = nearest(apply(seed, source), target)
                refined = kabsch(source, target[indices])
                if np.allclose(refined, seed, atol=1e-8, rtol=0):
                    break
                seed = refined
            candidates.append((seed, score(seed)))
        error = min(value for _, value in candidates)
    # Numerically equivalent fits should not be decided by round-off in the residuals.
    # Prefer the least rotation, then order remaining symmetries in STEP coordinates.
    equivalent = max(error, min(FIT_TIE_MM, tolerance))
    return min((pair for pair in candidates if pair[1] <= equivalent),
               key=lambda pair: (-round(np.trace(pair[0][:3, :3]), 8), *pair[0].round(6).ravel()))


def register(source, target, tolerance=0.05, preferred=None, *, attachments=None):
    """Return each accepted transform and an audit of every named product."""
    preferred = preferred or {}
    attachments = attachments or {}
    points = {}
    matrices, records = {}, {}
    for name in sorted(source.keys() | target.keys()):
        if name not in source or name not in target:
            records[name] = {"status": "source-only" if name in source else "target-only"}
            continue
        a, b = landmarks(source[name]), landmarks(target[name])
        volume_a, _ = solid_measure(source[name])
        volume_b, _ = solid_measure(target[name])
        if not len(a) or not len(b):
            records[name] = {"status": "no-landmarks"}
            continue
        points[name] = a, b
        matrix, error = fit(a, b, tolerance * .1, (preferred[name],) if name in preferred else (),
                            attachments.get(name))
        rms = residual(matrix, a, b)
        delta = abs(volume_a - volume_b)
        same_volume = delta <= max(0.001, max(abs(volume_a), abs(volume_b)) * 1e-5)
        records[name] = {"status": "rigid" if error <= tolerance and same_volume else "shape-mismatch",
                         "rms_mm": rms, "volume_delta_mm3": delta}
        if name in attachments:
            records[name]["attachment_error_mm"] = attachment_error(matrix, attachments[name])
        if records[name]["status"] == "rigid":
            matrices[name] = matrix
    # Symmetric parts can have several exact fits. Prefer a transform supported by
    # another part, or a configured mate, when it explains the same landmarks.
    shared = {}
    for matrix in matrices.values():
        key = tuple(np.round(matrix.ravel(), 4))
        shared.setdefault(key, [0, matrix])[0] += 1
    choices = [matrix for _, matrix in sorted(shared.values(), key=lambda row: -row[0])]
    for name, matrix in matrices.items():
        if name in preferred or np.allclose(matrix, IDENTITY, atol=1e-6):
            continue
        a, b = points[name]
        for candidate in choices:
            if np.linalg.norm(apply(candidate, a.mean(axis=0)) - b.mean(axis=0)) > tolerance:
                continue
            rms = residual(candidate, a, b)
            pin_error = attachment_error(candidate, attachments.get(name))
            if pin_error <= tolerance and rms <= min(tolerance, records[name]["rms_mm"] + .005):
                matrices[name] = candidate
                records[name]["rms_mm"] = rms
                if name in attachments:
                    records[name]["attachment_error_mm"] = pin_error
                break
    return matrices, dict(sorted(records.items()))

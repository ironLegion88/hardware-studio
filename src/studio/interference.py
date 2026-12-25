"""Sample CAD solid separation over a fitted mechanism."""

from itertools import combinations

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location

from .registration import solid_measure


def moved(shape, matrix):
    transform = gp_Trsf()
    transform.SetValues(*matrix[:3].ravel())
    return shape.Moved(TopLoc_Location(transform))


def bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return [box.CornerMin().Coord(), box.CornerMax().Coord()]


def separation(a, b):
    distance = BRepExtrema_DistShapeShape(a, b)
    if not distance.IsDone():
        return None
    return distance.Value()


def overlap_volume(a, b):
    intersection = BRepAlgoAPI_Common(a, b)
    if not intersection.IsDone():
        return None
    volume, _ = solid_measure(intersection.Shape())
    return max(0.0, volume)


def endpoints_touch(source, target, first, second):
    volumes = [overlap_volume(shapes[first], shapes[second]) for shapes in (source, target)]
    return all(volume is not None and volume <= 1e-6 for volume in volumes)


def check(model, values, clearance=1, excluded=(), mate_tolerance=.001):
    if clearance <= 0 or mate_tolerance < 0:
        raise ValueError("clearance must be positive and mate tolerance nonnegative")
    names = [name for name in model.shapes if name not in excluded and name in model.targets]
    motion = model.solve(values[-1])[0]
    bodies = {part: joint["id"] for joint in model.catalogue["joints"] for part in joint["parts"]}
    pairs = np.array([(a, b) for a, b in combinations(range(len(names)), 2)
                      if (names[a] in motion or names[b] in motion)
                      and bodies.get(names[a]) != bodies.get(names[b])], dtype=int).reshape(-1, 2)
    static = {name: bounds(model.shapes[name]) for name in names if name not in motion}
    if not len(pairs):
        return {"clearance_mm": clearance, "mates": [], "frames": [
            {"value": value, "contacts": [], "unresolved": []} for value in values]}
    a, b = pairs.T

    def prepared(shapes):
        box = np.array([static[name] if name in static and shapes is not model.targets else bounds(shapes[name])
                        for name in names])
        gap = np.maximum(box[a, 0] - box[b, 1], box[b, 0] - box[a, 1]).clip(0)
        return np.flatnonzero(np.linalg.norm(gap, axis=1) <= clearance + mate_tolerance)

    def measure(shapes, indices):
        for index in indices:
            i, j = pairs[index]
            first, second = names[i], names[j]
            yield int(index), separation(shapes[first], shapes[second])

    first = {index for index, distance in measure(model.shapes, prepared(model.shapes))
             if distance is not None and distance <= mate_tolerance}
    last = set()
    for index, distance in measure(model.targets, first & set(prepared(model.targets))):
        if distance is None or distance > mate_tolerance:
            continue
        names_at_pair = [names[i] for i in pairs[index]]
        if endpoints_touch(model.shapes, model.targets, *names_at_pair):
            last.add(index)
    frames = []
    for value in values:
        matrices = model.solve(value)[0]
        shapes = model.shapes | {name: moved(model.shapes[name], matrix) for name, matrix in matrices.items()}
        contacts, unresolved = [], []
        for index, distance in measure(shapes, set(prepared(shapes)) - last):
            first_name, second_name = (names[i] for i in pairs[index])
            if distance is None:
                unresolved.append([first_name, second_name])
            elif distance < clearance:
                row = {"parts": [first_name, second_name], "gap_mm": distance, "status": "clearance"}
                if distance <= mate_tolerance:
                    volume = overlap_volume(shapes[first_name], shapes[second_name])
                    row["overlap_mm3"] = volume
                    row["status"] = ("unresolved-contact" if volume is None else
                                     "overlap" if volume > 1e-6 else "touching")
                contacts.append(row)
        frames.append({"value": value, "contacts": sorted(contacts, key=lambda row: row["gap_mm"]),
                       "unresolved": unresolved})
    return {"clearance_mm": clearance, "mates": [[names[i] for i in pairs[index]] for index in sorted(last)],
            "frames": frames}

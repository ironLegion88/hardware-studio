"""Render fitted poses and staged disassembly through the regular Blender worker."""

import re
from time import perf_counter

import numpy as np

from .interference import check
from .motion import smootherstep
from .pipeline import CAD, RenderJob, bom, encode_loop, glb, kicad, sketch, workspace
from .poses import fit_model
from .records import item, merge_parts, update_manifest, write_json
from .step import read_shapes, read_step


def sample_times(count):
    if type(count) is not int or not 2 <= count <= 180:
        raise ValueError("sample count must be an integer in [2, 180]")
    return [i / (count - 1) for i in range(count)]


def driver_value(t, driver, timing):
    settle = timing.get("settle", 0)
    if not 0 <= settle < 1:
        raise ValueError("driver settle must be in [0, 1)")
    progress = min(1, t / (1 - settle))
    ease = timing.get("ease", "smootherstep")
    if ease == "smootherstep":
        progress = smootherstep(progress)
    elif ease != "linear":
        raise ValueError(f"unknown driver easing {ease}")
    lo, hi = driver["range"]
    return lo + progress * (hi - lo)


def interference_values(driver, settings):
    count = settings.get("frame_count", 25)
    evenly_spaced = sample_times(settings.get("interference_count", count))
    uniform = np.linspace(*driver["range"], len(evenly_spaced))
    rendered = [driver_value(t, driver, settings.get("timing", {})) for t in sample_times(count)]
    return sorted(set(uniform.tolist()) | set(rendered))


def sequence(job, root, name, looks, times, motion, *, steps=()):
    config = job.config
    camera = next(iter(config.cameras.values()))
    entries, plate = [], None
    records = None
    for look in looks:
        start = perf_counter()
        destination = root / f"{name}-{look}"
        destination.mkdir(parents=True, exist_ok=True)
        frames = [(t, destination / f"{i:03}.png") for i, t in enumerate(times)]
        rendered = job.render(camera, look, frames, steps=steps, geometry=records is None, motion=motion,
                              outlines=look == "line-art" or bool(
                                  steps and job.settings.get("explode_outlines", True)))
        if records is None:
            records = rendered
        file = destination / "anchors.json"
        write_json(file, {"assembly": config.assembly, "size": camera.get("size", [800, 640]), "frames": records})
        paths = [path for _, path in frames]
        encode_loop(job.tools, paths, job.settings.get("loop_width", 800), root,
                    name=f"{name}-{look}", matte_color=job.settings.get("motion_matte", "#f6f8fa"))
        entries.append(item(config, file, "data", f"{name} · {look} anchors", "Projected CAD coordinates"))
        for suffix, kind in (("gif", "render"), ("mp4", "video")):
            entries.append(item(config, root / f"{name}-{look}.{suffix}", kind, f"{name} · {look}", CAD))
        entries.extend(item(config, path, "render", f"{name} · {look} · {path.stem}", CAD) for path in paths)
        if look == "line-art" and steps:
            plate = paths[-1], records[-1]["anchors"]
        print(f"{name}-{look}: {perf_counter() - start:.3f} s", flush=True)
    return entries, plate


def stills(job, model, root, settings):
    config = job.config
    camera = next(iter(config.cameras.values()))
    job.settings = job.settings | job.settings.get("stills", {})
    entries = []
    for look in config.looks:
        frames, motion = [], []
        for name, value in settings.get("stills", model.catalogue["driver"]["values"]).items():
            frames.append((0, root / f"{config.project}-{name}-{look}.png"))
            motion.append((value, model.solve(value)[0]))
        if frames:
            job.render(camera, look, frames, motion=motion, outlines=look == "line-art")
        entries.extend(item(config, path, "render", path.stem, CAD) for _, path in frames)
    value = model.catalogue["driver"]["values"][settings.get("explode_from", settings["to"])]
    anchor = model.solve(value)[0]
    for name, colours in job.settings.get("colourways", {}).items():
        path = root / f"colourway-{name}.png"
        job.render(camera, "lit-day", [(0, path)], motion=[(value, anchor)], colourway=colours)
        entries.append(item(config, path, "render", f"Provisional colourway {name}", CAD))
    return entries


def run_sequence(config, tools, *, kind="build", from_pose=None):
    if "mechanism" not in config.settings:
        raise ValueError("configure [poses] and [mechanism] first")
    settings = config.settings["mechanism"]
    products = read_shapes(config.step)
    model = fit_model(config, products)
    meshes, step_report = read_step(config.step, config.settings.get("deflection_mm", .12), products=products)
    if kind != "build":
        merge_parts(config.parts, config.assembly, [(m.id, m.name) for m in meshes], config.settings.get("origins", {}))
    root = config.output / "renders"
    root.mkdir(parents=True, exist_ok=True)
    entries = []
    report = config.output / "registration.json"
    write_json(report, {"parts": model.report})
    entries.append(item(config, report, "data", "Registration and endpoint residuals", "STEP geometry fit"))
    blockers = [part for part, row in model.report.items() if row["status"] != "rigid"
                or max(row.get("endpoint_rms_mm", 0), row.get("source_rms_mm", 0))
                > settings.get("tolerance_mm", .05)]
    if blockers:
        raise ValueError("pose endpoint audit failed; see registration.json: " + ", ".join(blockers))
    if kind == "build":
        entries.extend(glb(config, meshes, step_report))
        entries.extend(kicad(config, tools))
        entries.extend(bom(config))

    driver = model.catalogue["driver"]
    with workspace(config) as work:
        job = RenderJob(config, tools, work, meshes)
        if kind in ("build", "pose"):
            times = sample_times(settings.get("frame_count", 25))
            values = [driver_value(t, driver, settings.get("timing", {})) for t in times]
            motion = [(value, model.solve(value)[0]) for value in values]
            files, _ = sequence(job, root, "transform", settings.get("looks", ["lit-day", "line-art"]), times, motion)
            entries.extend(files)
        if kind in ("build", "explode") and config.explode:
            name = from_pose or settings.get("explode_from", settings["to"])
            motion = (driver["values"][name], model.at(name))
            times = sample_times(job.settings.get("frame_count", 25))
            files, plate = sequence(job, root, "explode", settings.get("explode_looks", ["line-art"]),
                                    times, [motion] * len(times), steps=job.steps())
            entries.extend(files)
            if kind == "build":
                entries.extend(sketch(config, tools, job, motion=[motion], plate=plate))
        if kind == "build":
            entries.extend(stills(job, model, root, settings))
    if kind == "build":
        start = perf_counter()
        ignore = settings.get("interference_ignore")
        excluded = [part for part in model.shapes if ignore and re.search(ignore, part)]
        values = interference_values(driver, settings)
        path = config.output / "interference.json"
        write_json(path, check(model, values, settings.get("clearance_mm", 1), excluded) | {
            "excluded": excluded,
        })
        entries.append(item(config, path, "data", "Solid interference and clearance", "STEP solid separation"))
        print(f"interference: {perf_counter() - start:.3f} s", flush=True)
        update_manifest(config, entries)
    return entries

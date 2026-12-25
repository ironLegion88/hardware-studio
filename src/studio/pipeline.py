import json
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import imageio_ffmpeg
from PIL import Image

from .motion import motion_steps
from .records import (
    item,
    make_bom,
    merge_parts,
    read_json,
    update_manifest,
    write_json,
    write_text,
)

HERE = Path(__file__).resolve().parent
CAD = "CAD render, not a photo"
DRAWING = "CAD-based assembly drawing"


@dataclass
class Tools:
    blender: str | None = None
    kicad: str | None = None
    ffmpeg: str | None = None

    def find(self, name, *, required=True):
        explicit = getattr(self, name) or os.environ.get("STUDIO_" + name.upper())
        command = explicit or ("kicad-cli" if name == "kicad" else name)
        resolved = shutil.which(command) or (str(Path(command).resolve()) if Path(command).is_file() else None)
        if not resolved and name == "ffmpeg" and not explicit:
            resolved = imageio_ffmpeg.get_ffmpeg_exe()
        if not resolved and required:
            raise ValueError(f"{command} unavailable; set --{name} or STUDIO_{name.upper()}")
        return resolved


def run(args, env=None):
    result = subprocess.run(args, text=True, encoding="utf-8", errors="replace", capture_output=True, env=env)
    if result.returncode:
        raise ValueError(f"{args[0]} exited {result.returncode}\n{result.stdout[-5000:]}\n{result.stderr[-5000:]}")


@contextmanager
def workspace(config):
    config.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".studio-", dir=config.output) as temp:
        yield Path(temp)


def meshes_for(config):
    from .step import read_step

    if not config.step:
        raise ValueError("this command requires a STEP source")
    return read_step(config.step, config.settings.get("deflection_mm", .12))


def glb(config, meshes=None, report=None):
    from .glb import write_glb

    if meshes is None:
        meshes, report = meshes_for(config)
    target = config.output / "models" / f"{config.assembly}.glb"
    with workspace(config) as work:
        raw = work / "raw.glb"
        compressed = work / "compressed.glb"
        write_glb(raw, meshes, compress=False)
        write_glb(compressed, meshes)
        report.update(raw_bytes=raw.stat().st_size, compressed_bytes=compressed.stat().st_size)
        target.parent.mkdir(parents=True, exist_ok=True)
        compressed.replace(target)
    merge_parts(config.parts, config.assembly, [(m.id, m.name) for m in meshes], config.settings.get("origins", {}))
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return [item(config, target, "model", f"{config.assembly} named CAD assembly", "STEP tessellation")]


def kicad(config, tools):
    if not config.boards:
        return []
    executable = tools.find("kicad")
    env = os.environ.copy()
    installed = Path(executable).resolve().parent.parent / "share/kicad/3dmodels"
    if installed.is_dir():
        env.setdefault("KICAD10_3DMODEL_DIR", str(installed))
    target = config.output / "pcb"
    target.mkdir(parents=True, exist_ok=True)
    items = []
    with workspace(config) as work:
        for board in config.boards:
            model = work / f"{board.stem}.glb"
            run([executable, "pcb", "export", "glb", "--subst-models", "-f", "-o", model, board], env)
            model.replace(target / model.name)
            items.append(item(config, target / model.name, "model", f"{board.stem} PCB", "KiCad model"))
            for side in ("top", "bottom", "3d"):
                png = work / f"{board.stem}-{side}.png"
                rotation = ["--rotate", "40,0,35", "--perspective"] if side == "3d" else []
                run([executable, "pcb", "render", "-o", png, "--width", "900", "--height=680",
                     "--background", "transparent", "--side", "top" if side == "3d" else side,
                     *rotation, board], env)
                png.replace(target / png.name)
                items.append(item(config, target / png.name, "render", f"{board.stem} · {side}", CAD))
    return items


def bom(config):
    target = config.output / "bom.md"
    credit = config.settings.get("mechanism", {}).get("sketch_credit")
    write_text(target, (f"{credit}\n\n" if credit else "") + make_bom(read_json(config.parts)["parts"]))
    return [item(config, target, "data", "Assembly bill of materials", "Part origins and quantities from parts.json")]


class RenderJob:
    def __init__(self, config, tools, work, meshes=None):
        from .glb import write_glb
        from .step import Mesh

        self.config, self.tools, self.work = config, tools, work
        self.library = read_json(HERE / "looks.json")
        self.materials = read_json(HERE / "materials.json")
        self.settings = config.settings.get("render", {})
        self.parts = {part["id"]: part for part in read_json(config.parts)["parts"]}
        self.names = {}
        alternate = config.settings["sources"].get("render_glb")
        if alternate:
            self.model = config.path(alternate)
            self.names = {name: name for name in self.settings["render_nodes"]}
        else:
            if meshes is None:
                meshes, _ = meshes_for(config)
            self.model = work / "render.glb"
            # Blender truncates long object names. Use internal IDs for the interchange file.
            self.names = {f"p{i:05}": mesh.id for i, mesh in enumerate(meshes)}
            write_glb(self.model, [
                Mesh(key, mesh.name, mesh.primitives) for key, mesh in zip(self.names, meshes, strict=True)
            ], compress=False)
        self.parts = {key: self.parts[name] for key, name in self.names.items()}
        self.keys = {name: key for key, name in self.names.items()}
        hide_pattern = self.settings.get("hide_pattern")
        self.hidden = [
            key for key, part in self.parts.items()
            if self.names[key] in self.settings.get("hide", []) or
            (hide_pattern and re.search(hide_pattern, self.names[key])) or
            (self.settings.get("hide_placeholders", False) and part["origin"] == "placeholder")
        ]

    def camera(self, key):
        name = self.settings.get(key)
        return self.config.cameras[name] if name else next(iter(self.config.cameras.values()))

    def steps(self):
        if not self.config.explode:
            raise ValueError("configure explode.json before running explode")
        steps = motion_steps(read_json(self.config.explode), set(self.names.values()),
                             self.config.assembly, self.settings.get("step_delays", {}))
        for step in steps:
            step["parts"] = [self.keys[name] for name in step["parts"]]
        return steps

    def render(self, camera, name, frames, *, steps=(), outlines=False, geometry=False, motion=None, colourway=None):
        look = self.library[name] | self.settings.get("look_overrides", {}).get(name, {})
        job_path, records = self.work / "job.json", self.work / "records.json"
        settings = dict(self.settings)
        settings["dimensions"] = [
            dict(spec, parts=[self.keys[part] for part in spec["parts"]])
            for spec in settings.get("dimensions", [])
        ]
        parts = {}
        colourway = colourway or {}
        for key, base in self.parts.items():
            part = parts[key] = dict(base)
            if colourway.get("cad"):
                part.pop("render_material", None)
                part.pop("render_color", None)
                continue
            for rule in self.settings.get("materials", []):
                if re.search(rule["pattern"], part["id"]):
                    part.setdefault("render_material", rule["material"])
                    if "color" in rule:
                        part.setdefault("render_color", rule["color"])
                    break
            if isinstance(preset := part.get("render_material"), str):
                finish = dict(self.materials[preset])
                part["render_color"] = colourway.get(preset, part.get("render_color", finish.pop("color")))
                part["render_material"] = finish
        inputs = [{"t": t, "path": str(path)} for t, path in frames]
        if motion is not None:
            for frame, (value, matrices) in zip(inputs, motion, strict=True):
                frame["driver"] = value
                frame["transforms"] = {self.keys[part]: matrix.tolist() for part, matrix in matrices.items()}
        payload = {
            "model": str(self.model), "records": str(records), "camera": camera, "look": look,
            "steps": steps, "outlines": outlines, "geometry": geometry, "settings": settings,
            "parts": parts, "hidden": self.hidden,
            "fit_ignore": [self.keys[n] for n in self.settings.get("fit_ignore", [])],
            "frames": inputs,
        }
        if motion is not None:
            payload["edge_look"] = self.library["line-art"] | {"outline": .8}
        write_json(job_path, payload)
        run([self.tools.find("blender"), "-b", "-t", str(self.settings.get("threads", 4)),
             "--python-exit-code", "1", "-P", HERE / "blender/scene.py", "--", job_path])
        data = read_json(records)
        for frame in data:
            frame["anchors"] = {self.names[key]: value for key, value in frame["anchors"].items()}
        if look["background"]:
            for _, path in frames:
                matte(path, look["background"])
        return data


def matte(path, background):
    source = Image.open(path).convert("RGBA")
    image = Image.new("RGB", source.size, background)
    image.paste(source, (0, 0), source)
    image.save(path)


def render(config, tools, job=None):
    if job is None:
        with workspace(config) as work:
            return render(config, tools, RenderJob(config, tools, work))
    target = config.output / "renders"
    target.mkdir(parents=True, exist_ok=True)
    items = []
    for camera_name, camera in config.cameras.items():
        for look in config.looks:
            staged = job.work / f"{camera_name}-{look}.png"
            job.render(camera, look, [(0, staged)], outlines=look == "blueprint")
            path = target / staged.name
            staged.replace(path)
            items.append(item(config, path, "render", f"{config.assembly} · {camera_name} · {look}", CAD))
    return items


def encode_loop(tools, paths, width, target, cap=8_000_000, *, name="explode", matte_color="#f6f8fa"):
    ffmpeg = tools.find("ffmpeg")
    duration = 5.6
    sequence = [*paths, *[paths[-1]] * 3, *paths[-2:0:-1], *[paths[0]] * 3]
    delay = int(duration * 1000 / len(sequence) / 10) * 10
    images = []
    for path in paths:
        source = Image.open(path).convert("RGBA")
        factor = min(width / source.width, 1080 / source.height)
        source = source.resize(tuple(max(1, round(n * factor)) for n in source.size), Image.Resampling.LANCZOS)
        frame = Image.new("RGB", source.size, matte_color)
        frame.paste(source, (0, 0), source)
        images.append(frame)
    positions = {path: i for i, path in enumerate(paths)}
    ordered = [images[positions[path]] for path in sequence]
    gif = target / f"{name}.gif"
    for palette_size in (128, 64, 32):
        pal = [image.quantize(colors=palette_size) for image in ordered]
        pal[0].save(gif, save_all=True, append_images=pal[1:], duration=delay, loop=0, optimize=True)
        if gif.stat().st_size <= cap:
            break
    else:
        raise ValueError("README GIF exceeds 8 MB; reduce the output width or frame count")
    for i, image in enumerate(ordered):
        image.save(target / f".movie-{i:03}.png")
    try:
        run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(1000 / delay),
             "-i", target / ".movie-%03d.png", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", target / f"{name}.mp4"])
    finally:
        for i in range(len(ordered)):
            (target / f".movie-{i:03}.png").unlink()


def explode(config, tools, job=None, *, from_pose=None):
    if config.settings.get("mechanism"):
        from .sequence import run_sequence

        return run_sequence(config, tools, kind="explode", from_pose=from_pose)
    if job is None:
        with workspace(config) as work:
            return explode(config, tools, RenderJob(config, tools, work))
    steps = job.steps()
    settings = job.settings
    count = settings.get("frame_count", 18)
    if type(count) is not int or not 2 <= count <= 60:
        raise ValueError("frame_count must be an integer in [2, 60]")
    times = settings.get("frame_times", [i / (count - 1) for i in range(count)])
    if len(times) != count or times[0] != 0 or times[-1] != 1 or any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("frame_times must increase from 0 to 1 with frame_count entries")
    target = config.output / "renders"
    frames_dir = target / "explode-frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    frames = [(t, job.work / f"{index:03}.png") for index, t in enumerate(times, 1)]
    look = settings.get("explode_look", "blueprint")
    camera = job.camera("explode_camera")
    records = job.render(camera, look, frames, steps=steps, outlines=settings.get("explode_outlines", True),
                         geometry=True)
    paths = []
    for _, path in frames:
        destination = frames_dir / path.name
        path.replace(destination)
        paths.append(destination)
    metadata = target / "explode-anchors.json"
    write_json(metadata, {"assembly": config.assembly, "size": camera.get("size", [800, 640]), "frames": records})
    shutil.copyfile(paths[0], target / "explode-rest.png")
    shutil.copyfile(paths[-1], target / "explode-expanded.png")
    encode_loop(tools, paths, settings.get("loop_width", 800), target)
    return [
        item(config, metadata, "data", "Per-frame anchor and dimension geometry", "Projected CAD coordinates"),
        item(config, target / "explode-rest.png", "render", "Assembled CAD", CAD),
        item(config, target / "explode-expanded.png", "render", "Exploded CAD", CAD),
        item(config, target / "explode.gif", "render", "Assembly and disassembly loop", CAD),
        item(config, target / "explode.mp4", "video", "Assembly and disassembly video", CAD),
        *(item(config, path, "render", f"Explode frame {i}", CAD) for i, path in enumerate(paths, 1)),
    ]


def sketch(config, tools, job=None, *, motion=None, plate=None):
    from .sketch import sketch_plate

    if job is None:
        with workspace(config) as work:
            return sketch(config, tools, RenderJob(config, tools, work))
    time = 1 if config.explode else 0
    model = job.work / "sketch-model.png"
    if plate is None:
        geometry = job.render(job.camera("sketch_camera"), "line-art" if motion else "blueprint", [(time, model)],
                              steps=job.steps() if time else (), geometry=True, outlines=True, motion=motion)
        anchors = geometry[0]["anchors"]
    else:
        model, anchors = plate
    target = config.output / "renders" / "sketch.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    parts = {p["id"]: p for p in job.parts.values()}
    selected = job.settings.get("sketch_labels")
    drawings = [(target, "Labelled assembly drawing", anchors)]
    if selected is not None:
        unknown = set(selected) - set(anchors)
        if unknown:
            raise ValueError(f"sketch_labels include hidden or unknown parts: {sorted(unknown)}")
        drawings = [
            (target, "Assembly drawing with selected callouts", {name: anchors[name] for name in selected}),
            (target.with_name("sketch-detail.png"), "Assembly drawing with all visible part callouts", anchors),
        ]
    items = []
    for path, caption, callouts in drawings:
        sketch_plate(path, model, callouts, parts, config.settings.get("mechanism", {}).get("sketch_credit"))
        items.extend(item(config, entry, "render", caption, DRAWING)
                     for entry in (path, path.with_suffix(".svg")))
    return items


def build(config, tools):
    if config.settings.get("mechanism"):
        from .sequence import run_sequence

        return run_sequence(config, tools)
    items = []

    def step(name, fn, *args):
        start = perf_counter()
        items.extend(fn(config, *args))
        print(f"{name}: {perf_counter() - start:.3f} s", flush=True)

    if config.step:
        start = perf_counter()
        meshes, report = meshes_for(config)
        print(f"step: {perf_counter() - start:.3f} s", flush=True)
        step("glb", glb, meshes, report)
    if config.boards:
        step("kicad", kicad, tools)
    if config.step and config.cameras:
        with workspace(config) as work:
            start = perf_counter()
            job = RenderJob(config, tools, work, meshes)
            print(f"render input: {perf_counter() - start:.3f} s", flush=True)
            if config.looks:
                step("render", render, tools, job)
            if config.explode:
                step("explode", explode, tools, job)
            step("sketch", sketch, tools, job)
    if config.parts.exists():
        step("bom", bom)
    start = perf_counter()
    update_manifest(config, items)
    print(f"manifest: {perf_counter() - start:.3f} s", flush=True)
    return items


def pose(config, tools):
    from .sequence import run_sequence

    return run_sequence(config, tools, kind="pose")

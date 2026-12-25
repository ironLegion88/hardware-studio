import math
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

LOOKS = ("readme-light", "readme-dark", "blueprint", "lit-day", "lit-lamp", "line-art")
ORIGINS = ("designed", "bought", "adapted", "placeholder")


def vector(values, size=3):
    if len(values) != size or any(type(x) not in (int, float) or not math.isfinite(x) for x in values):
        raise ValueError(f"expected {size} finite numbers")
    return tuple(values)


@dataclass(frozen=True)
class Config:
    root: Path
    project: str
    assembly: str
    step: Path | None
    boards: tuple[Path, ...]
    parts: Path
    explode: Path | None
    output: Path
    manifest: Path
    cameras: dict
    looks: tuple[str, ...]
    settings: dict

    def path(self, value):
        return (self.root / value).resolve()


def load_config(path):
    path = Path(path).resolve()
    root = path.parent
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    source = data.get("sources", {})
    if data.get("mechanism"):
        reference = data["poses"][data["mechanism"]["from"]]
        if "step" in source and (root / source["step"]).resolve() != (root / reference).resolve():
            raise ValueError("sources.step must match the mechanism reference pose")
        source = data["sources"] = source | {"step": reference}
    project = data["project"]
    assembly = data.get("assembly", project)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", project) or not re.fullmatch(r"[a-zA-Z0-9_-]+", assembly):
        raise ValueError("project and assembly must be file-safe identifiers")
    step = (root / source["step"]).resolve() if "step" in source else None
    boards = tuple((root / board).resolve() for board in source.get("boards", []))
    if not step and not boards:
        raise ValueError("configure at least one STEP or KiCad source")
    if len({board.stem.casefold() for board in boards}) != len(boards):
        raise ValueError("KiCad board basenames must be unique")
    looks = tuple(data.get("looks", LOOKS[:2]))
    if len(set(looks)) != len(looks) or any(look not in LOOKS for look in looks):
        raise ValueError(f"looks must be unique presets from {LOOKS}")
    cameras = data.get("cameras", {})
    if step and not cameras and looks:
        raise ValueError("configure a camera or set looks = []")
    for name, camera in cameras.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError("camera names must be file-safe identifiers")
        position, target = vector(camera["position"]), vector(camera["target"])
        if position == target or camera.get("type", "ortho") not in ("ortho", "perspective"):
            raise ValueError(f"invalid camera {name}")
        width, height = vector(camera.get("size", [800, 640]), 2)
        if any(type(n) is not int or n < 16 or n > 4096 for n in (width, height)):
            raise ValueError("camera image size must be 16–4096 integer pixels")
        if camera.get("ortho_mm", 1) <= 0 or camera.get("focal_mm", 50) <= 0:
            raise ValueError("camera scale and focal length must be positive")
    defaults = data.get("origins", {})
    if defaults.get("default", "designed") not in ORIGINS:
        raise ValueError("invalid default origin")
    if defaults.get("default") == "adapted" and not defaults.get("adapted_from", {}).get("name"):
        raise ValueError("adapted defaults require origins.adapted_from.name")
    output = (root / data.get("output", "media")).resolve()
    manifest = (root / data.get("manifest", "media/manifest.json")).resolve()
    if not output.is_relative_to(root) or not manifest.is_relative_to(root):
        raise ValueError("output and manifest must be inside the config directory")
    return Config(
        root, project, assembly, step, boards,
        (root / data.get("parts", "cad/parts.json")).resolve(),
        (root / data["explode"]).resolve() if "explode" in data else None,
        output, manifest, cameras, looks, data,
    )

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

VENDORS = re.compile(
    r"pixhawk|jetson|holybro|esp32|devkitc|cytron|matek|aocoda|radiomaster|rhino|hq[ _-]?prop",
    re.I,
)
FASTENERS = re.compile(
    r"\b(?:ISO|DIN)[ _-]*\d+\b|\bbearings?(?=\s+\d|$)|\b(?:screws?|washers?|nuts?|fasteners?)$",
    re.I,
)
FASTENER_SPEC = re.compile(r"\b((?:ISO|DIN)\s*\d+\s+M\d+(?:\.\d+)?(?:\s*[x×]\s*\d+(?:\.\d+)?)?)\b", re.I)
PLACEHOLDERS = re.compile(r"^KO\b|envelopes?|keep[ _-]?outs?|swept[ _-]?dis[ck]s?", re.I)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def origin_fields(name, defaults):
    if PLACEHOLDERS.search(name):
        origin = "placeholder"
    elif (FASTENERS.search(name.replace("_", " ")) or VENDORS.search(name)
          or (defaults.get("bought") and re.search(defaults["bought"], name))):
        origin = "bought"
    else:
        origin = defaults.get("default", "designed")
    fields = {"origin": origin, "origin_guess": True}
    if origin == "adapted":
        fields["adapted_from"] = defaults["adapted_from"]
    return fields


def unique_names(names):
    reserved = set(names)
    taken = set()
    counts = Counter()
    for name in names:
        base = name or "unnamed"
        counts[base] += 1
        candidate = base
        if not name or candidate in taken:
            candidate = f"{base}~{counts[base]}"
            while candidate in reserved or candidate in taken:
                counts[base] += 1
                candidate = f"{base}~{counts[base]}"
        taken.add(candidate)
        yield candidate


def merge_parts(path, assembly, names, defaults):
    record = read_json(path) if path.exists() else {"assembly": assembly, "units": "mm", "parts": []}
    if record["assembly"] != assembly or record["units"] != "mm":
        raise ValueError("parts.json must match the configured assembly and use mm")
    ids = {part["id"] for part in record["parts"]}
    if len(ids) != len(record["parts"]):
        raise ValueError("parts.json contains duplicate ids")
    additions = [
        {"id": id_, "name": name or id_, "qty": 1, **origin_fields(name or id_, defaults)}
        for id_, name in names if id_ not in ids
    ]
    if additions or not path.exists():
        record["parts"].extend(additions)
        write_json(path, record)
    return record


def credit(part):
    adapted = part.get("adapted_from", {})
    return " · ".join(filter(None, (adapted.get("name"), adapted.get("url"), adapted.get("licence"))))


def markdown_cell(value):
    return str(value).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def make_bom(parts):
    rows = Counter()
    for part in parts:
        source = credit(part) or part.get("vendor") or part.get("supplier") or part.get("source", "")
        notes = part.get("notes", "")
        if part.get("origin_guess"):
            notes = f"{notes} (origin provisional)".strip()
        name = part["name"]
        specification = FASTENER_SPEC.search(name) if part["origin"] == "bought" else None
        if specification:
            name = specification[1].upper().replace("×", "X")
        key = (name, part["origin"], source, notes, part.get("model", ""))
        rows[key] += part["qty"]
    lines = ["| Qty | Part | Origin | Vendor or source | Notes |", "| ---: | --- | --- | --- | --- |"]
    for (name, origin, source, notes, model), qty in rows.items():
        details = " · ".join(filter(None, (notes, model)))
        lines.append("| " + " | ".join(map(markdown_cell, (qty, name, origin, source, details))) + " |")
    return "\n".join(lines) + "\n"


def item(config, path, kind, caption, claims):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    record = {
        "id": path.relative_to(config.output).with_suffix("").as_posix() + path.suffix,
        "path": path.relative_to(config.root).as_posix(),
        "kind": kind,
        "alt": caption,
        "caption": caption,
        "claims": claims,
        "bytes": path.stat().st_size,
        "sha256": digest,
    }
    if config.settings.get("credit"):
        record["credit"] = config.settings["credit"]
    return record


def update_manifest(config, items):
    old = read_json(config.manifest) if config.manifest.exists() else {"project": config.project, "items": []}
    if old["project"] != config.project:
        raise ValueError("manifest project does not match config")
    if "manifest_credit" in config.settings:
        old["credit"] = config.settings["manifest_credit"]
    existing = {entry["path"]: entry for entry in old["items"]}
    for entry in items:
        previous = existing.get(entry["path"], {})
        existing[entry["path"]] = {**entry, **previous, **{key: entry[key] for key in ("bytes", "sha256")}}
    old["items"] = list(existing.values())
    write_json(config.manifest, old)

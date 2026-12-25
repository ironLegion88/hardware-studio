import argparse
import sys
from pathlib import Path

from . import pipeline
from .config import load_config
from .records import update_manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build STEP and KiCad media.")
    parser.add_argument("command", choices=("glb", "kicad", "render", "pose", "explode", "sketch", "bom", "build"))
    parser.add_argument("--config", type=Path, default=Path("studio.toml"))
    parser.add_argument("--from-pose", help="Named starting pose for explode")
    for tool in ("blender", "kicad", "ffmpeg"):
        parser.add_argument(f"--{tool}", help=f"Path to {tool} executable")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        tools = pipeline.Tools(args.blender, args.kicad, args.ffmpeg)
        command = getattr(pipeline, args.command)
        if args.from_pose and (args.command != "explode" or not config.settings.get("mechanism")):
            parser.error("--from-pose requires explode and a configured mechanism")
        if args.command == "build":
            command(config, tools)
        elif args.from_pose:
            update_manifest(config, command(config, tools, from_pose=args.from_pose))
        else:
            entries = command(config) if args.command in ("glb", "bom") else command(config, tools)
            update_manifest(config, entries)
    except (KeyError, OSError, RuntimeError, StopIteration, TypeError, ValueError) as exc:
        print(f"studio {args.command}: {exc}", file=sys.stderr)
        return 1
    return 0

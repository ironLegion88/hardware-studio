# Hardware Studio

Turn a STEP assembly and KiCad boards into README media from one TOML file. Build a named GLB, theme-aware renders, a labelled assembly drawing, an explode loop, and a bill of materials from the same CAD.

[![CI](https://github.com/ironLegion88/hardware-studio/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/ironLegion88/hardware-studio/actions/workflows/ci.yml)
[MIT licence](LICENSE) · [Configuration](docs/config.md) · [File formats](docs/formats.md) · [Model library](docs/parts-library.md)

[![Exploded CAD preview of the ProxiMesh node box](https://raw.githubusercontent.com/ironLegion88/proximesh/fa6b8ff2fdca98198008685c5af7693880be427e/hardware/cad/node-box/out/preview/assembly_exploded.png)](https://github.com/ironLegion88/proximesh/tree/develop/hardware/cad/node-box)

**Example assembly** · ProxiMesh node box, from the project's source CAD.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Blender 4.3](https://www.blender.org/download/). For PCB output, install [KiCad 10](https://www.kicad.org/download/), including the standard 3D models if the board uses them.

```sh
git clone --branch develop https://github.com/ironLegion88/hardware-studio.git
cd hardware-studio
uv sync --locked --python 3.13
```

Put the executables on `PATH` or supply `--blender /path/to/blender` and `--kicad /path/to/kicad-cli` on the command line. The encoder uses FFmpeg from `PATH` or the installed Python wheel.

## Quick start

1. Export a named STEP assembly (AP242 recommended).
2. Save this as `studio.toml` in your project and set the STEP path. Use STEP coordinates in mm for the camera.

```toml
project = "my-assembly"
parts = "cad/parts.json"
looks = ["readme-light", "readme-dark", "blueprint"]
output = "media"
manifest = "media/manifest.json"

[sources]
step = "cad/out/assembly.step"
# Optional: boards = ["hardware/carrier.kicad_pcb"]

[cameras.hero]
type = "ortho"
position = [180, -220, 150]
target = [0, 0, 0]
size = [800, 640]
```

3. Run from the Hardware Studio clone, substituting your project's config path.

```sh
uv run studio build --config ../my-assembly/studio.toml
```

4. Review the origin guesses in `cad/parts.json`. To add an animation, write `cad/explode.json` with the generated part IDs and set `explode = "cad/explode.json"` beside `parts`. The [file-format examples](docs/formats.md) show a complete explode step. Rerun the same build command.

The build keeps your edits to existing part entries. It adds new STEP products, then refreshes the generated files and their manifest hashes. Publish the README media from your own project repository.

## Looks

| Preset | Use |
| --- | --- |
| `readme-light` | Neutral studio on a light ground |
| `readme-dark` | Neutral studio on a dark ground |
| `blueprint` | Drafting ink, shaded surfaces, and origin marks |
| `lit-day` | Soft window key and cool fill, with alpha |
| `lit-lamp` | Warm spot and shadow fill, with alpha |
| `line-art` | Light surface fills, silhouette ink, and crease lines |

Use a `<picture>` element in GitHub to select a still by colour scheme. Set an informative alt on the fallback.

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/renders/hero-readme-dark.png">
  <img src="media/renders/hero-readme-light.png" alt="Assembled enclosure and connector openings">
</picture>
```

## Commands

| Command | Writes |
| --- | --- |
| `studio glb` | Draco-compressed GLB and provisional part records |
| `studio kicad` | GLB and top, bottom, and isometric views for each board |
| `studio render` | A still per camera and look |
| `studio pose` | Fitted joint catalogue, motion frames, driver and anchor records, GIF, and MP4 |
| `studio explode` | Frames with projected anchors, endpoint stills, README GIF, and MP4 |
| `studio sketch` | Labelled SVG and PNG from the model and part records |
| `studio bom` | Markdown bill of materials with source and origin |
| `studio build` | All configured outputs, with a media manifest |

Each command accepts `--config`. Run `uv run ruff check` and `uv run pytest` to check the clone. Tests that need Blender or KiCad skip when the corresponding tool is absent.

## Move a linkage

![Toy slider-crank cycling between two STEP exports](docs/toy-linkage.gif)

Export the mechanism at both ends of travel with the same product names, then configure
`[poses]` and `[mechanism]`. The studio fits rigid bodies from the two exports and uses
two-point constraints to solve slider travel and link rotation from the driver.
Review `registration.json` and the fitted joint catalogue before using the motion.
Run `studio explode --from-pose raised` to disassemble the named raised pose. A full
build also samples solid clearance along the travel. See [configuration](docs/config.md#mechanisms)
for the toy-style slider-crank setup.

## Limits

- STEP exports need named products for useful anchor IDs. Instance suffixes are stable for an unchanged source export. A CAD reorder can renumber duplicate instances.
- The GLB preserves product-level colour. Face-specific finishes and manufacturing tolerances stay in the source CAD.
- Sketches embed a raster rendering of visible model edges in SVG. Leaders and text remain SVG elements. A large assembly may need subsystem drawings for README-width legibility.
- Origin guesses need review. A label can describe an occluded part, and its projected metadata records whether there is a visible surface for the leader.
- Pose fitting covers two exports, fixed-axis rotations, sliders, and planar two-point rocker–slider links. Symmetric parts can need explicit body assignments. Interference is sampled at configured driver values.
- PCB render completeness depends on your KiCad model paths. Check vendor redistribution terms before publishing any output containing third-party geometry.

## Credits and licence

Hardware Studio code is [MIT](LICENSE). CAD import uses [Open CASCADE](https://dev.opencascade.org/) and [OCP](https://github.com/CadQuery/OCP). [Blender](https://www.blender.org/) renders assemblies and [KiCad](https://www.kicad.org/) renders boards. Binary geometry uses [DracoPy](https://github.com/seung-lab/DracoPy) and [NumPy](https://numpy.org/). Image and video output use [Pillow](https://python-pillow.github.io/), [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg), and [FFmpeg](https://ffmpeg.org/). Generated media follows the licences of its source assets.

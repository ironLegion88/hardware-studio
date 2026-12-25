# Configuration

Paths resolve against the directory containing `studio.toml`. Coordinates and distances are in the STEP frame and millimetres. Output and manifest paths stay inside the project, so their entries can be copied to a hosting service using repository-relative paths.

## Project

| Key | Meaning |
| --- | --- |
| `project` | Required file-safe identifier for the manifest |
| `assembly` | File-safe assembly identifier, defaults to `project` |
| `credit` | Optional default credit added to generated manifest entries |
| `manifest_credit` | Optional single assembly-level credit at the top of the media manifest |
| `parts` | Part records, defaults to `cad/parts.json` |
| `explode` | Optional path to the translation steps |
| `output` | Output directory, defaults to `media` |
| `manifest` | Defaults to `media/manifest.json` |
| `deflection_mm` | Tessellation deflection, defaults to `0.12` |
| `looks` | Built-in presets from [looks.json](../src/studio/looks.json), defaults to both README looks |
| `sources.step` | STEP path |
| `sources.boards` | Array of KiCad board paths with unique stems |
| `sources.render_glb` | Optional local uncompressed, Z-up-on-import GLB for detailed renders. Name meshes as in the render part records. The named export still comes from STEP. |
| `origins.default` | Fallback origin, defaults to `designed` |
| `origins.adapted_from` | Inline table with `name` and optional `url` and `licence`. Required with an adapted fallback. |
| `origins.bought` | Optional regular expression for additional bought product names. Placeholder names take precedence. |

Configure a STEP source, boards, or both. Use `looks = []` and omit camera tables for geometry-only STEP projects. A boards-only project needs no camera tables.

## Cameras

Add one `[cameras.NAME]` table per view. A still is generated for each camera and selected look.

| Key | Meaning |
| --- | --- |
| `position`, `target` | Required camera position and point to aim at |
| `size` | Width and height in pixels, defaults to `[800, 640]` |
| `type` | `ortho` (default) or `perspective` |
| `ortho_mm` | Optional fixed horizontal scale for an orthographic camera. With no fixed scale the camera fits visible bounds. |
| `focal_mm` | Perspective focal length, defaults to 50 mm |
| `margin` | Fit padding per side, defaults to 0.10 of the fitted span |
| `animated_fit` | Orthographic exploded view reframes each sample, defaults to false |
| `up_axis` | Blender tracking up axis, defaults to `Y` |

## Optional render controls

| Key under `[render]` | Meaning |
| --- | --- |
| `samples`, `threads` | Cycles samples per lit still and Blender threads. Defaults 16 and 4. |
| `explode_camera`, `sketch_camera` | Camera names. Default is the first camera. |
| `explode_look` | Preset for explode frames, defaults to `blueprint` |
| `explode_outlines` | Enable visible edge outlines in blueprint frames, defaults to true |
| `frame_count` | Number of samples including both endpoints, defaults to 18, range 2–60 |
| `frame_times` | Optional increasing samples between 0 and 1 inclusive, otherwise evenly spaced |
| `loop_width` | Target loop width in pixels, defaults to 800. For tall images the encoder caps the height at 1080 px. |
| `hide` | Array of part IDs to omit from stills, animations, and sketches |
| `hide_pattern` | Regular expression for part IDs to omit from all views |
| `hide_placeholders` | Also omit placeholder-origin parts, defaults to false |
| `sketch_labels` | Optional list of visible part IDs for the README drawing. With this set, the studio also writes the full drawing as `sketch-detail.png` and `sketch-detail.svg`. |
| `fit_ignore` | Part IDs omitted from camera fitting but still rendered |
| `render_nodes` | When using `sources.render_glb`, give every mesh name as imported into Blender |
| `step_delays` | Map explode labels to spring delays within 0–1 |
| `explode_framing` | Optional fixed-orientation dolly for a mechanism disassembly. Supply final `target`, final `ortho_mm`, and optionally `duration` as a fraction of the sequence. |
| `light_target`, `light_scale` | Optional light aim in mm and scale relative to the preset rig. The defaults use the visible bounds. |
| `look_overrides.NAME` | Optional per-project overrides of the preset data keys. `background = false` preserves alpha. For drawing looks, `override_origins` enables a part's `drawing_origin` and `dashed_placeholders` controls dashed lines. |
| `dimensions` | Array of dimension definitions for per-frame projection metadata |

A dimension definition has `axis` (label), `parts` (IDs for combined bounds), `corners` (two XYZ corners where 0 is min and 1 is max), and `offset_mm` (the displacement of the dimension line). Optional `mm` supplies the nominal annotated length. The tool otherwise computes the segment length from the mesh bounds.

## Mechanisms

Use matching STEP product IDs. The export named by `from` provides the rest geometry; if
`sources.step` is also set, it must be the same file. A fixed `ortho_mm` and aim keep
the rendered frames registered across all looks and both sequences.

```toml
[poses]
flat = "cad/flat.step"
raised = "cad/raised.step"

[mechanism]
from = "flat"
to = "raised"
driver = "angle"
values = {flat = 0, raised = 47}
timing = {ease = "smootherstep", settle = 0.05}
looks = ["lit-day", "line-art"]
stills = {flat = 0, halfway = 23.5, raised = 47}
catalogue = "cad/poses.json"
explode_from = "raised"
explode_looks = ["lit-day", "line-art"]
frame_count = 25
interference_count = 31
clearance_mm = 1.0

[[mechanism.links]]
id = "coupler"
slider = "Slider"
rocker = "Arm"
pins = ["Slider pin", "Pivot pin"]
parts = ["Link"]
rocker_parts = ["Pivot pin"]
```

Each link takes representative slider and rocker product IDs. Its two pin product
centres give the reference attachment points in slider-to-rocker order. When those
product IDs are also present in the target STEP, their centres constrain the body
fits and distinguish rotations that would fit the same symmetric surface.
Equivalent fits prefer the smallest rotation in STEP coordinates. Use
`slider_parts` or `rocker_parts` to assign symmetric hardware to a body. The solver
selects the closure branch that reaches the target STEP. Motion timing uses
normalized time with either `smootherstep` or `linear`;
`settle` is the fraction held at the target. Timing describes the rendered sequence.

Set `tolerance_mm` to override the default 0.05 mm endpoint tolerance. The build stops
before animating a failed registration. `interference_ignore` can exclude explicitly
named reference geometry via a regular expression. `sketch_credit` adds one assembly
credit to the drawing and BOM. The full build writes the clearance report and stills.
The scan checks every rendered transformation angle and the configured number of
evenly spaced angles across the same range.

`studio pose` renders just the fitted transformation. `studio explode --from-pose NAME`
uses either fitted endpoint as the start of disassembly. Without the flag it uses
`explode_from` or the target pose. An explode step can supply a `pattern` regular
expression in place of explicit `parts`. Set `render.explode_ease = "smootherstep"`
for independently staged ease-in and ease-out or leave the default spring.

## Material assignments

```toml
[[render.materials]]
pattern = "(?i)printed bracket"
material = "printed-matte"
color = "#465158"

[render.colourways.light]
printed-matte = "#c4c8c9"

[render.colourways.cad]
cad = true
```

The first matching rule applies, with explicit part values taking precedence.
See the [material library](../src/studio/materials.json) for supported preset names.
`render.shadow_plane_mm` can set the height of a shadow catcher for lit renders.
For mechanism stills, `render.stills` can override render settings. Set
`render.stills.shadow_at_bounds = true` to place a shadow catcher immediately
below each pose.

## Executables

Resolution order is CLI flag, environment variable, executable on `PATH`. FFmpeg can also come from the `imageio-ffmpeg` wheel.

| Flag | Environment | Executable |
| --- | --- | --- |
| `--blender` | `STUDIO_BLENDER` | `blender` |
| `--kicad` | `STUDIO_KICAD` | `kicad-cli` |
| `--ffmpeg` | `STUDIO_FFMPEG` | `ffmpeg` with libx264 |

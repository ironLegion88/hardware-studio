# Configuration

Paths resolve against the directory containing `studio.toml`. Coordinates and distances are in the STEP frame and millimetres. Output and manifest paths stay inside the project, so their entries can be copied to a hosting service using repository-relative paths.

## Project

| Key | Meaning |
| --- | --- |
| `project` | Required file-safe identifier for the manifest |
| `assembly` | File-safe assembly identifier, defaults to `project` |
| `credit` | Optional default credit added to generated manifest entries |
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
| `hide_placeholders` | Also omit placeholder-origin parts, defaults to false |
| `sketch_labels` | Optional list of visible part IDs for the README drawing. With this set, the studio also writes the full drawing as `sketch-detail.png` and `sketch-detail.svg`. |
| `fit_ignore` | Part IDs omitted from camera fitting but still rendered |
| `render_nodes` | When using `sources.render_glb`, give every mesh name as imported into Blender |
| `step_delays` | Map explode labels to spring delays within 0–1 |
| `light_target`, `light_scale` | Optional light aim in mm and scale relative to the preset rig. The defaults use the visible bounds. |
| `look_overrides.NAME` | Optional per-project overrides of the preset data keys. `background = false` preserves alpha. For drawing looks, `override_origins` enables a part's `drawing_origin` and `dashed_placeholders` controls dashed lines. |
| `dimensions` | Array of dimension definitions for per-frame projection metadata |

A dimension definition has `axis` (label), `parts` (IDs for combined bounds), `corners` (two XYZ corners where 0 is min and 1 is max), and `offset_mm` (the displacement of the dimension line). Optional `mm` supplies the nominal annotated length. The tool otherwise computes the segment length from the mesh bounds.

## Executables

Resolution order is CLI flag, environment variable, executable on `PATH`. FFmpeg can also come from the `imageio-ffmpeg` wheel.

| Flag | Environment | Executable |
| --- | --- | --- |
| `--blender` | `STUDIO_BLENDER` | `blender` |
| `--kicad` | `STUDIO_KICAD` | `kicad-cli` |
| `--ffmpeg` | `STUDIO_FFMPEG` | `ffmpeg` with libx264 |

# File formats

## Part records

```json
{
  "assembly": "my-assembly",
  "units": "mm",
  "parts": [
    {
      "id": "lid",
      "name": "Enclosure lid",
      "origin": "designed",
      "qty": 1,
      "material": "PETG, white",
      "source": "cad/source/lid.step"
    },
    {
      "id": "mount",
      "name": "Motor mount",
      "origin": "adapted",
      "qty": 1,
      "adapted_from": {"name": "Upstream design", "url": "https://example.org", "licence": "MIT"}
    }
  ]
}
```

Match `id` to a GLB node name. Allowed origins are `designed`, `bought`, `adapted`, and `placeholder`. The STEP export only appends entries. Remove or set `origin_guess` to false after review. Optional records include `source`, `material`, `vendor`, `supplier`, `model`, `changes`, `notes`, `mass_g`, `dims_mm`, and `cost`.

Optional render fields are `anchor` (XYZ fractions of a part's world bounds), `anchor_visible_from` (earliest explode time when its visible surface can be used), `render_color` (sRGB hex), `render_material` (`roughness`, `specular`, `metallic`, `subsurface`), and `drawing_origin` (used when a drawing override enables it).

The GLB uses Y-up metres. The records and camera, motion, and dimension inputs use the Z-up STEP frame in millimetres.

## Explode and poses

```json
{
  "assembly": "my-assembly",
  "steps": [
    {"parts": ["lid"], "dir": [0, 0, 1], "distance_mm": 35, "label": "Lift lid"},
    {"parts": ["mount"], "dir": [1, 0, 0], "distance_mm": 20, "label": "Withdraw mount"}
  ]
}
```

Steps start in order by default, overlap, and finish at the specified offsets. Directions are normalized. Offsets add if several steps move the same part.

`explode-anchors.json` contains `assembly`, `size` in pixels, and a `frames` array. Each frame has normalized time `t`, an `anchors` map keyed by part ID, and optional `dimensions`. Anchor `point` coordinates start at the upper-left of the frame. `exposed: true` means the ray reached that part before another surface. Occluded points remain available for staging. Dimension `origins` and `line` use the same pixel frame. The [poses schema](poses.schema.json) reserves a format for a future joint catalogue. This release reads only explode steps.

## Media manifest

```json
{
  "project": "my-assembly",
  "items": [
    {
      "id": "renders/hero-readme-light.png",
      "kind": "render",
      "path": "media/renders/hero-readme-light.png",
      "alt": "Assembled enclosure with a front connector cutout",
      "caption": "Enclosure assembly",
      "claims": "CAD render, not a photo"
    }
  ]
}
```

The builder adds `bytes` and `sha256` and refreshes them for generated paths. Captions, credits, and existing entries may be edited by hand. Audit the manifest after renaming or removing an asset, since unrelated entries can point to photos, measurements, or manual diagrams. Supporting fields include `poster`, `credit`, `conditions`, `source`, and `schema`. The paths are relative to the project config directory.

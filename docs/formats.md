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

Optional render fields are `anchor` (XYZ fractions of a part's world bounds), `anchor_visible_from` (earliest explode time when its visible surface can be used), `render_color` (sRGB hex), `render_material` (a named preset or a table of `roughness`, `specular`, `metallic`, and `subsurface`), and `drawing_origin` (used when a drawing override enables it).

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

`explode-anchors.json` contains `assembly`, `size` in pixels, and a `frames` array. Each frame has normalized time `t`, an `anchors` map keyed by part ID, and optional `dimensions`. Anchor `point` coordinates start at the upper-left of the frame. `exposed: true` means the ray reached that part before another surface. Occluded points remain available for staging. Dimension `origins` and `line` use the same pixel frame. Fitted sequences put the same records in `anchors.json` next to the frames and add a scalar `driver` value per frame.

The [poses schema](poses.schema.json) keeps the revolute record (`axis`, `pivot_mm`,
`range_deg`) and named endpoint maps. Prismatic joints use `axis` and `range_mm`.
A `link` supplies two reference `points_mm`, a plane-normal `axis`, its `slider`
and `rocker` joint IDs, and a closure `branch` (0 for the lower root, 1 for the
higher root). The `driver` maps endpoint names to one scalar range. Rocker angles
follow the driver and closed-loop sliders follow the distance constraint.

Machine fields carry `fit: true`. The writer keeps a `fit_baseline` copy to refresh
untouched fields on a new export while preserving field edits. Set `fit: false` to
lock a whole joint. Unique product names are recommended. If an export reorders
occurrences of the same name, inspect the suffix assignments and registration.

`registration.json` reports symmetric B-rep landmark RMS in millimetres and volume
difference per product. A fit can check changed seams against sampled exact CAD
faces. `interference.json` includes the configured clearance, pairs touching at
both endpoints, and per-sample separation, contact and intersection volume.
Zero distance alone is insufficient to determine overlap; the report runs a solid
intersection for non-mate contacts. Endpoint mate filtering applies to the entire
sampled trajectory. Review excluded reference bodies and unresolved pair queries
alongside the contacts.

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

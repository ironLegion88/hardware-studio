# Bought-part library

The library contains original primitive layouts for illustrative meshes. It uses product dimensions and measured component placement. Labels identify parts for credit. The meshes omit vendor geometry files, logos, and textures.

| Layout key | Geometry and source | Code licence |
| --- | --- | --- |
| `msp2807` | 2.8 in SPI TFT, PCB outline and mounting holes, glass, and approximate underside packages. Measured on the reference board. Cross-check with [LCDWiki's MSP2807 outline](https://www.lcdwiki.com/res/MSP2807/MSP2807_Size.pdf). | MIT |
| `hw465a` | HW-465A UPS, approximate components and holder, one generic 18650. Board footprint and height measured on the reference part. Compare the [module listing](https://manuals.plus/ae/1005006678141278) and [18650 form factor](https://www.molicel.com/product/inr-18650-m30a/). | MIT |
| `glyph-s3` | Glyph S3 GD004, outline and modeled components. Reference board outline and connector measurements. See [PCB Cupid](https://shop.pcbcupid.com/product/gd004) and [Espressif module dimensions](https://documentation.espressif.com/esp32-s3-mini-1_mini-1u_datasheet_en.pdf#page=42). | MIT |

The [layout functions](../src/studio/parts/layouts.py) list the dimensional arguments and material keys each model uses. From a Blender Python script with `src` on its module path, call `studio.parts.blender.make_part(kind, name, origin_mm, parameters, materials)`. Supply measurements in mm and a dictionary of Blender materials keyed by the finish names in the layout. The function returns the mesh object and a list of primitive feature records. Use `origin = "bought"` and include the source in the consumer's part record. These meshes illustrate assembly and are unsuitable for footprints or fit certification.

For a model you can lawfully use locally, place it in its assembly frame using Blender and export an uncompressed GLB. Set `sources.render_glb` and `render.render_nodes` in your local config. Use a local KiCad 3D model path for PCB components. Consult the asset licence before publishing a derivative or redistributing the model.

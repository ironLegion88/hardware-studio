"""Compose a drafting plate with selectable callouts and a raster edge layer."""

from base64 import b64encode
from html import escape

from PIL import Image, ImageDraw, ImageFont

from .records import write_text

INK = {"designed": "#16616a", "bought": "#525965", "adapted": "#364f82", "placeholder": "#756575"}
LEGEND = {
    "designed": "Designed · cyan rim", "bought": "Bought · grey",
    "adapted": "Adapted · source shown", "placeholder": "Placeholder · dashed",
}


def sketch_plate(path, model, anchors, parts, credit=None):
    font = ImageFont.load_default(size=15)
    title_font = ImageFont.load_default(size=22)
    source = Image.open(model).convert("RGBA")
    columns = [[], []]
    for name, pin in anchors.items():
        part = parts[name]
        x, y = pin["point"]
        text = part["name"]
        kind = part["origin"]
        if kind == "adapted":
            origin = part.get("adapted_from", {})
            text += " · " + origin.get("name", "source pending")
        if kind == "placeholder":
            text += " · placeholder"
        if part.get("origin_guess"):
            text += " *"
        if not pin["exposed"]:
            text += " [occluded]"
        columns[int(x > source.width / 2)].append((x, y, text, kind, pin["exposed"]))
    gutter = [max(180, round(max((font.getlength(e[2]) for e in col), default=0)) + 66) for col in columns]
    pad, title_y, pitch = gutter[0], 48, 21
    min_width = max(46 + sum(round(font.getlength(text)) + 26 for text in LEGEND.values()),
                    round(font.getlength(credit or "")) + 40)
    width = max(min_width, source.width + sum(gutter))
    height = max(source.height, pitch * max(map(len, columns))) + title_y + 74
    top = title_y + (height - title_y - 74 - source.height) // 2
    paper = "#f7f8fa"
    image = Image.new("RGB", (width, height), paper)
    image.paste(source, (pad, top), source)
    draw = ImageDraw.Draw(image)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<title>Labelled CAD drawing</title>',
        f'<rect width="100%" height="100%" fill="{paper}"/>',
        f'<image x="{pad}" y="{top}" width="{source.width}" height="{source.height}" '
        f'href="data:image/png;base64,{b64encode(model.read_bytes()).decode()}"/>',
    ]

    def label(text, x, y, color, size=15):
        draw.text((x, y), text, fill=color, font=title_font if size == 22 else font, anchor="ls")
        svg.append(f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" font-family="sans-serif" '
                   f'font-size="{size}">{escape(text)}</text>')

    label("Assembly drawing", 20, 32, "#212934", 22)
    for side, column in enumerate(columns):
        column.sort(key=lambda row: row[1])
        usable = height - 74 - title_y
        prev = title_y - pitch
        for index, (x, y, text, kind, exposed) in enumerate(column):
            y_px = min(max(y + top, prev + pitch), title_y + usable - (len(column) - index) * pitch)
            prev = y_px
            x, y = x + pad, y + top
            end = pad - 21 if side == 0 else pad + source.width + 21
            knee = end - 17 if side == 0 else end + 17
            color = INK[kind]
            if exposed:
                points = ((x, y), (end, y_px - 4), (knee, y_px - 4))
                draw.line(points, fill=color, width=1)
                draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=color)
                coords = " ".join(f"{a:.2f},{b:.2f}" for a, b in points)
                svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}"/>')
                svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2" fill="{color}"/>')
            text_x = knee - 8 - font.getlength(text) if side == 0 else knee + 8
            label(text, text_x, y_px, color)
    legend_x = 20
    for kind, message in LEGEND.items():
        label(message, legend_x, height - 37, INK[kind])
        legend_x += font.getlength(message) + 26
    label("CAD illustration   ·   * Provisional origin", 20, height - 13, "#525965")
    if credit:
        label(credit, 20, height - 60, "#525965")
    image.save(path)
    write_text(path.with_suffix(".svg"), "\n".join([*svg, "</svg>", ""]))

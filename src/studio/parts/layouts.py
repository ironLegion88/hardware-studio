"""Component layout in part-local millimetres, used by the Blender builder."""


def msp2807(add, P):
    L, W, T = (P[k] for k in ("TFT_L", "TFT_W", "TFT_PCB_T"))
    glass_l, glass_t, glass_u = (
        P[k] for k in ("TFT_GLASS_L", "TFT_GLASS_T", "TFT_GLASS_FAR")
    )
    holes = [(u, v, P["TFT_HOLE_D"]) for u in (3, 78) for v in (3.2, 46.8)]
    add("TFT red PCB", (L / 2, W / 2, T / 2), (L, W, T), "red", holes=holes)
    add(
        "Touch panel bezel",
        (glass_u + glass_l / 2, 25, T + (glass_t - 0.35) / 2),
        (glass_l, W, glass_t - 0.35),
        "polymer",
    )
    add(
        "Glass face",
        (glass_u + glass_l / 2, 25, T + glass_t - 0.175),
        (glass_l - 0.4, W - 0.4, 0.35),
        "glass",
    )
    # Inset only for shading. The source face stays at GLASS_FRONT_Z.
    add(
        "Active area",
        (11 + 58.5 / 2, 25, T + glass_t + 0.008),
        (58.5, 43.5, 0.016),
        "active",
    )
    add("SD socket", (28, 13.2, -1.35), (29, 24, 2.7), "steel")
    add("SD insertion slot", (15, 13.2, -2.78), (1.2, 19, 0.16), "polymer")
    add("Touch controller", (64, 36, -0.65), (6.4, 4.4, 1.3), "polymer")
    add("Regulator", (62, 23, -0.55), (3, 2.5, 1.1), "polymer")
    for i in range(8):
        for y in (33.3, 38.7):
            add(
                "Touch IC contacts",
                (61.6 + i * 0.65, y, -0.22),
                (0.32, 1.25, 0.36),
                "steel",
            )
    for x, y in [
        (51, 22),
        (55, 24),
        (60, 18),
        (65, 26),
        (67, 31),
        (69, 14),
        (70, 40),
        (76, 31),
    ]:
        add("TFT passives", (x, y, -0.36), (1.8, 1.05, 0.72), "passive")
    x = L - P["TFT_HDR_EDGE"]
    for i in range(14):
        y = P["TFT_HDR_SPAN"][0] + i * 2.54
        add("TFT header spacer", (x, y, -1.51), (2.54, 2.54, 2.54), "polymer")
        add("TFT header pin", (x, y, -4.15), (0.64, 0.64, 8.3), "gold")
        if i < 9:
            add(
                "TFT jumper housing",
                (x, y, -(P["TFT_DUPONT_DROP"] + 2.78) / 2),
                (2.54, 2.54, P["TFT_DUPONT_DROP"] - 2.78),
                "polymer",
            )


def hw465a(add, P):
    L, W, T = (P[k] for k in ("UPS_L", "UPS_W", "UPS_PCB_T"))
    inset = P["UPS_HOLE_INSET"]
    holes = [
        (u, v, P["UPS_HOLE_D"]) for u in (inset, L - inset) for v in (inset, W - inset)
    ]
    add("UPS PCB", (L / 2, W / 2, T / 2), (L, W, T), "green", holes=holes)
    for x, y, d, h in [(31, 14, 8, 8), (31, 29, 8, 8), (61, 15, 7, 7), (70, 15, 6, 6)]:
        add("UPS electrolytic", (x, y, -h / 2), (d, d, h), "metal-dark", cylinder=2)
        add(
            "Capacitor crown", (x, y, -h), (d - 0.5, d - 0.5, 0.14), "steel", cylinder=2
        )
    for name, x, y, a, b, h in [
        ("Shielded inductor", 44, 29, 10.8, 10.8, 5),
        ("Boost IC", 45, 15, 5, 5, 1.3),
        ("Power package", 16, 17, 7.5, 6.8, 2),
        ("Power package", 17, 25, 7.5, 6.8, 2),
        ("Power package", 62, 29, 8, 7, 2),
    ]:
        add(name, (x, y, -h / 2), (a, b, h), "metal-dark" if h == 5 else "polymer")
    for x, y in [
        (11, 11),
        (13, 14),
        (18, 29),
        (20, 12),
        (23, 10),
        (29, 8),
        (35, 12),
        (38, 15),
        (40, 10),
        (48, 14),
        (50, 10),
        (53, 9),
        (55, 26),
        (57, 26),
        (65, 23),
        (71, 25),
        (74, 30),
        (77, 31),
    ]:
        add("UPS passives", (x, y, -0.42), (2.1, 1.25, 0.84), "passive")
    for y in (9, 16, 25, 32):
        add("UPS output pads", (82, y, -0.13), (4, 3, 0.26), "gold")
    u = -P["UPS_USBC_OVERHANG"] + P["UPS_USBC_DEPTH"] / 2
    add(
        "UPS USB-C shell",
        (u, 21, -P["UPS_USBC_H"] / 2),
        (P["UPS_USBC_DEPTH"], P["UPS_USBC_W"], P["UPS_USBC_H"]),
        "steel",
    )
    add("UPS USB-C aperture", (-0.97, 21, -1.63), (0.08, 7.65, 2.15), "polymer")

    start, end = P["UPS_HOLDER_GAP_USB"], L - P["UPS_HOLDER_GAP_OUT"]
    middle = (start + end) / 2
    for v in (10.7, 31.3):
        add("Holder bed", (middle, v, T + 0.75), (end - start, 20.4, 1.5), "polymer")
        for side in (-1, 1):
            add(
                "Holder rail",
                (middle, v + side * 9.5, T + 4.5),
                (end - start, 1.7, 9),
                "polymer",
            )
        for x in (start + 2, end - 2):
            add("Holder stop", (x, v, T + 11), (4, 20.4, 22), "polymer")
        for x in (middle - 33.25, middle + 33.25):
            add("Cell contact", (x, v, T + 10.8), (1.2, 8, 6.2), "steel")
    axis_z = T + 1.5 + 18.6 / 2
    add(
        "18650 cell jacket",
        (middle, 10.7, axis_z),
        (65.2, 18.6, 18.6),
        "cell",
        cylinder=0,
    )
    for x in (middle - 32.35, middle + 32.35):
        add("Cell end cap", (x, 10.7, axis_z), (0.5, 17.9, 17.9), "steel", cylinder=0)
    add(
        "Positive terminal",
        (middle - 32.4, 10.7, axis_z),
        (0.4, 7, 7),
        "steel",
        cylinder=0,
    )


def glyph_s3(add, P):
    width, length, thickness = (P[k] for k in ("GLYPH_W", "GLYPH_L", "GLYPH_T"))
    holes = [(u, v, 2.5) for u in (2.35, width - 2.35) for v in (2.9, length - 2.6)]
    add(
        "Glyph PCB",
        (width / 2, length / 2, thickness / 2),
        (width, length, thickness),
        "green",
        holes=holes,
    )
    add(
        "ESP32-S3 module substrate",
        (width / 2, 40.7, thickness + 0.5),
        (15.4, 20.6, 1.0),
        "polymer",
    )
    add(
        "ESP32-S3 module shield",
        (width / 2, 37.8, thickness + 1.4),
        (14.7, 12.6, 1.0),
        "steel",
    )
    for i, h in enumerate((4.9, 6.1, 3.2, 5.4, 3.2, 6.1, 4.9)):
        add(
            "Antenna trace",
            (4.55 + i * 2.22, 47.3, thickness + 1.02),
            (0.55, h, 0.04),
            "gold",
        )
        if i < 6:
            y = 49.95 if i % 2 == 0 else 45.25
            add(
                "Antenna trace",
                (5.66 + i * 2.22, y, thickness + 1.02),
                (2.23, 0.55, 0.04),
                "gold",
            )
    for x, y, width_mm, length_mm, height_mm, name in [
        (6.7, 25.8, 6.5, 4.0, 4.25, "JST connector"),
        (16.3, 22.6, 3.5, 4.3, 1.8, "Boot switch"),
        (16.3, 16.7, 3.5, 4.3, 1.8, "Reset switch"),
        (2.65, 8.9, 2.8, 7.5, 3.1, "Slide switch"),
        (9.7, 14.5, 3.2, 5.3, 2.2, "Crystal"),
        (6.4, 22.1, 2.8, 2.8, 1, "Regulator"),
        (9.8, 22.1, 2.8, 2.8, 1, "Regulator"),
    ]:
        mat = "steel" if name in ("Crystal", "JST connector") else "polymer"
        add(name, (x, y, thickness + height_mm / 2), (width_mm, length_mm, height_mm), mat)
    for y in (22.6, 16.7):
        add(
            "Switch button",
            (16.3, y, thickness + 1.88),
            (2.5, 2.5, 0.16),
            "steel",
            cylinder=2,
        )
    for x, y in [
        (4, 17),
        (5.4, 15),
        (5.4, 11),
        (8, 9),
        (10, 8),
        (13, 8),
        (15, 12),
        (17, 10),
        (18, 9),
        (12.7, 20),
        (11.5, 27),
        (13.2, 27),
        (17, 28),
        (18.4, 30),
    ]:
        add("Glyph passives", (x, y, thickness + 0.32), (1, 1.15, 0.64), "passive")
    depth, w, h = (P[k] for k in ("UPS_USBC_DEPTH", "UPS_USBC_W", "UPS_USBC_H"))
    add(
        "Glyph USB-C shell",
        (width / 2, depth / 2 - P["GLYPH_USBC_OVERHANG"], thickness + h / 2),
        (w, depth, h),
        "steel",
    )
    add(
        "Glyph USB-C aperture",
        (width / 2, -0.47, thickness + h / 2),
        (7.65, 0.08, 2.15),
        "polymer",
    )
    for x, pins, first in [(1.29, 12, 16.6), (width - 1.29, 16, 6.4)]:
        for i in range(pins):
            y = first + 2.54 * i
            add("Glyph pin spacer", (x, y, -1.25), (2.54, 2.54, 2.5), "polymer")
            add("Glyph pin", (x, y, -2.85), (0.64, 0.64, 5.7), "gold")
            add(
                "Glyph gold pad",
                (x, y, thickness),
                (1.65, 1.65, 0.08),
                "gold",
                cylinder=2,
            )

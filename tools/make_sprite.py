"""Dibuja pixel art nativo (128x120) de Chispa: gata calicó épica inspirada en el
Lobo Rojo de Radagon, con melena de fuego, espada de piedra estelar en la boca,
cola con punta de llama y cristales flotantes. Estilo pixel art tipo Dead Cells.

Salida: art/cat.png (nativo con alfa) y art/preview.png (4x sobre fondo oscuro).
"""

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter

W, H = 128, 120
OUT = "#1a1230"

# --- paleta ---------------------------------------------------------------- #
W_HI, W_L, W_M, W_S, W_D = "#fff8ec", "#f2e6d8", "#d9c7bb", "#b49c9e", "#8a7490"
O_HI, O_L, O_M, O_S, O_D = "#ffc35a", "#ff9f3a", "#f07a24", "#c24e1c", "#8f2f24"
B_HI, B_L, B_M, B_S = "#6a5a8a", "#4a3b66", "#33274c", "#241a38"
F_HI, F_L, F_M, F_R, F_D, F_DD = "#ffe27a", "#ffb43e", "#ff8028", "#e8432b", "#b02538", "#7a1a3a"
G_W, G_HI, G_L, G_M, G_S, G_D, G_DD = "#f2feff", "#b8f4ff", "#6fe0ff", "#3fa9ff", "#3f6cf0", "#4a3bd0", "#2c2280"
E_Y, E_O, E_D = "#ffe066", "#ffb02e", "#3a1c2e"
P_L, P_M, P_D = "#ffb0c0", "#e86a8a", "#a83c66"
GOLD, GOLD_HI, GOLD_D = "#ffcf5a", "#fff0a8", "#c07a2a"


def rgba(hex_color, alpha=255):
    r, g, b = ImageColor.getrgb(hex_color)
    return (r, g, b, alpha)


def new():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def shift_mask(mask, dx, dy):
    out = Image.new("L", mask.size, 0)
    out.paste(mask, (dx, dy))
    return out


def outlined(img, color=OUT, radius=2):
    dil = (
        img.getchannel("A")
        .filter(ImageFilter.MaxFilter(2 * radius + 1))
        .point(lambda v: 255 if v > 0 else 0)
    )
    base = Image.new("RGBA", img.size, rgba(color))
    base.putalpha(dil)
    return Image.alpha_composite(base, img)


def add(canvas, layer, radius=2, color=OUT):
    return Image.alpha_composite(canvas, outlined(layer, color, radius))


def overlay(base, top, clip=None):
    if clip is not None:
        a = ImageChops.multiply(top.getchannel("A"), clip)
        top = top.copy()
        top.putalpha(a)
    return Image.alpha_composite(base, top)


def edge_band(sil, dx, dy, color, alpha):
    """Franja de sombra/brillo en un borde de la silueta."""
    a = sil.getchannel("A")
    shifted = shift_mask(a, dx, dy)
    edge = ImageChops.subtract(a, shifted)
    layer = Image.new("RGBA", sil.size, rgba(color))
    layer.putalpha(edge.point(lambda v: int(v * alpha / 255)))
    return layer


def shade(sil, dark=(40, 24, 72), light=(255, 255, 255), d=2, l=2, da=95, la=70):
    """Sombra abajo-derecha y luz arriba-izquierda, recortadas a la silueta."""
    a = sil.getchannel("A")
    res = sil
    if isinstance(dark, str):
        dark = ImageColor.getrgb(dark)
    if isinstance(light, str):
        light = ImageColor.getrgb(light)
    dark = tuple(dark[:3])
    light = tuple(light[:3])
    if da:
        lay = Image.new("RGBA", sil.size, dark + (255,))
        lay.putalpha(ImageChops.subtract(a, shift_mask(a, -d, -d - 1)).point(lambda v: int(v * da / 255)))
        res = Image.alpha_composite(res, lay)
    if la:
        lay = Image.new("RGBA", sil.size, light + (255,))
        lay.putalpha(ImageChops.subtract(a, shift_mask(a, l, l + 1)).point(lambda v: int(v * la / 255)))
        res = Image.alpha_composite(res, lay)
    return res


def cubic(p0, p1, p2, p3, n):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def ellipse(d, box, fill):
    d.ellipse((int(round(box[0])), int(round(box[1])), int(round(box[2])), int(round(box[3]))), fill=fill)


def poly(d, pts, fill):
    d.polygon([(int(round(x)), int(round(y))) for x, y in pts], fill=fill)


def scale_pts(pts, cx, cy, s, dx=0, dy=0):
    return [(cx + (x - cx) * s + dx, cy + (y - cy) * s + dy) for x, y in pts]


# =========================================================================== #
#  PIEZAS
# =========================================================================== #


def build_tail():
    pts = cubic((92, 84), (110, 88), (123, 64), (112, 40), 260)

    def rad(t):
        return 5.0 + 3.2 * math.sin(math.pi * min(1.0, 0.15 + t * 0.95))

    base = new()
    d = ImageDraw.Draw(base)
    for i, (x, y) in enumerate(pts):
        t = i / (len(pts) - 1)
        r = rad(t)
        ellipse(d, (x - r, y - r, x + r, y + r), W_L)

    band = new()
    bd = ImageDraw.Draw(band)

    def band_range(t0, t1, color, shrink=1.0):
        for i, (x, y) in enumerate(pts):
            t = i / (len(pts) - 1)
            if t0 <= t <= t1:
                r = rad(t) * shrink
                ellipse(bd, (x - r, y - r, x + r, y + r), color)

    band_range(0.16, 0.30, O_L)
    band_range(0.40, 0.54, B_L)
    band_range(0.60, 0.70, O_L)
    base = overlay(base, band, base.getchannel("A"))

    # brillo interior en las bandas
    hi = new()
    hd = ImageDraw.Draw(hi)
    for i, (x, y) in enumerate(pts):
        t = i / (len(pts) - 1)
        if 0.47 <= t <= 0.58:
            r = rad(t) * 0.55
            ellipse(hd, (x - r - 1, y - r - 1, x + r - 1, y + r - 1), B_HI)
    base = overlay(base, hi, base.getchannel("A"))

    # sombra / luz
    base = shade(base, d=2, l=2, da=110, la=55)

    # punta de llama
    flame = new()
    fd = ImageDraw.Draw(flame)
    poly(
        fd,
        [(103, 45), (98, 35), (104, 37), (109, 16), (114, 35), (121, 27), (122, 40), (119, 47), (108, 48)],
        F_M,
    )
    poly(fd, [(106, 44), (101, 36), (106, 38), (109, 24), (112, 38), (117, 34), (117, 44), (112, 46)], F_L)
    poly(fd, [(108, 43), (110, 30), (112, 39), (113, 43)], F_HI)
    flame = shade(flame, dark=(122, 26, 58), light=F_HI, d=1, l=1, da=120, la=80)
    base = overlay(base, flame)
    return base


def build_far_hind():
    lay = new()
    d = ImageDraw.Draw(lay)
    poly(d, [(70, 88), (80, 88), (82, 104), (82, 114), (66, 114), (67, 105), (70, 98)], W_M)
    ellipse(d, (64, 104, 84, 115), W_M)
    lay = shade(lay, d=2, l=2, da=85, la=35)
    d = ImageDraw.Draw(lay)
    d.line([(71, 108), (71, 113)], fill=W_D)
    d.line([(77, 108), (77, 113)], fill=W_D)
    return lay


def build_body():
    lay = new()
    d = ImageDraw.Draw(lay)
    ellipse(d, (40, 56, 100, 100), W_L)
    ellipse(d, (38, 64, 60, 98), W_L)
    # mechones de barriga
    for tri in (
        [(50, 94), (54, 102), (58, 95)],
        [(60, 95), (65, 103), (70, 96)],
        [(72, 95), (77, 102), (82, 96)],
        [(42, 86), (44, 97), (50, 92)],
    ):
        poly(d, tri, W_L)

    sil = lay.getchannel("A")

    # manchas calicó
    patches = new()
    pd = ImageDraw.Draw(patches)
    poly(
        pd,
        [(52, 54), (78, 50), (90, 56), (86, 65), (79, 63), (75, 71), (69, 66), (63, 75), (59, 67), (52, 70)],
        O_L,
    )
    ellipse(pd, (58, 56, 74, 64), O_HI)
    poly(
        pd,
        [(82, 52), (104, 54), (104, 90), (97, 92), (91, 82), (86, 86), (82, 76), (88, 71), (82, 66), (88, 61), (82, 57)],
        B_L,
    )
    ellipse(pd, (86, 58, 96, 66), B_HI)
    ellipse(pd, (52, 78, 60, 86), O_L)
    lay = overlay(lay, patches, sil)

    lay = shade(lay, d=3, l=2, da=80, la=55)
    return lay


def build_haunch():
    lay = new()
    d = ImageDraw.Draw(lay)
    ellipse(d, (78, 76, 102, 107), W_L)
    poly(d, [(84, 94), (98, 94), (102, 106), (101, 114), (82, 114), (83, 106)], W_L)
    ellipse(d, (80, 104, 104, 115), W_HI)

    sil = lay.getchannel("A")
    patches = new()
    pd = ImageDraw.Draw(patches)
    ellipse(pd, (82, 74, 103, 92), B_L)
    ellipse(pd, (86, 77, 95, 83), B_HI)
    ellipse(pd, (94, 88, 102, 96), O_L)
    lay = overlay(lay, patches, sil)
    lay = shade(lay, d=3, l=2, da=85, la=55)
    d = ImageDraw.Draw(lay)
    for x in (88, 95):
        d.line([(x, 108), (x, 113)], fill=W_D)
    return lay


def build_far_front():
    lay = new()
    d = ImageDraw.Draw(lay)
    poly(d, [(48, 88), (58, 88), (62, 105), (61, 114), (46, 114), (47, 106), (50, 98)], W_M)
    ellipse(d, (44, 104, 62, 115), W_M)
    lay = shade(lay, d=2, l=2, da=85, la=30)
    d = ImageDraw.Draw(lay)
    for x in (50, 55):
        d.line([(x, 108), (x, 113)], fill=W_D)
    return lay


def build_near_front():
    lay = new()
    d = ImageDraw.Draw(lay)
    poly(d, [(36, 86), (52, 86), (46, 104), (43, 113), (24, 114), (23, 107), (32, 102), (33, 94)], W_L)
    ellipse(d, (22, 104, 44, 115), W_HI)

    sil = lay.getchannel("A")
    patches = new()
    pd = ImageDraw.Draw(patches)
    ellipse(pd, (34, 82, 52, 98), O_L)
    ellipse(pd, (37, 84, 46, 90), O_HI)
    lay = overlay(lay, patches, sil)
    lay = shade(lay, d=3, l=2, da=85, la=60)
    d = ImageDraw.Draw(lay)
    for x in (29, 35):
        d.line([(x, 108), (x, 113)], fill=W_M)
    return lay


MANE_OUTER = [
    (44, 48), (56, 40), (62, 27), (66, 40), (76, 31), (74, 46), (86, 40), (78, 54),
    (90, 56), (80, 64), (88, 72), (78, 76), (82, 88), (70, 84), (70, 96), (60, 88),
    (56, 102), (48, 90), (40, 102), (38, 88), (28, 98), (30, 82), (20, 86), (26, 72),
    (18, 70), (26, 64), (34, 58),
]


def build_mane():
    lay = new()
    d = ImageDraw.Draw(lay)
    poly(d, MANE_OUTER, F_R)
    poly(d, scale_pts(MANE_OUTER, 50, 70, 0.82, -2, -2), F_M)
    poly(d, scale_pts(MANE_OUTER, 48, 68, 0.60, -4, -3), F_L)
    poly(d, scale_pts(MANE_OUTER, 46, 66, 0.38, -5, -3), F_HI)
    lay = shade(lay, dark=(92, 18, 48), light=(255, 244, 200), d=2, l=2, da=95, la=45)
    return lay


def build_head(mouth_open=False):
    lay = new()
    d = ImageDraw.Draw(lay)

    # orejas
    poly(d, [(25, 42), (21, 18), (27, 14), (40, 35)], W_L)
    poly(d, [(43, 35), (57, 15), (62, 19), (58, 42)], W_L)
    poly(d, [(22, 19), (18, 10), (26, 15)], W_L)
    poly(d, [(58, 17), (64, 10), (62, 20)], W_L)

    # cabeza
    ellipse(d, (22, 36, 58, 64), W_L)
    ellipse(d, (38, 34, 56, 54), W_L)
    # mejillas peludas
    poly(d, [(22, 50), (15, 56), (22, 57), (16, 63), (26, 63)], W_L)
    poly(d, [(55, 48), (64, 52), (58, 56), (63, 61), (54, 62)], W_L)
    # flequillo
    poly(d, [(36, 38), (39, 32), (43, 38), (47, 33), (50, 40)], W_L)
    # mofletes redondos
    ellipse(d, (18, 54, 34, 68), W_L)
    ellipse(d, (36, 56, 54, 66), W_L)

    sil = lay.getchannel("A")

    # manchas calicó
    patches = new()
    pd = ImageDraw.Draw(patches)
    # naranja: lado izquierdo (oreja + frente)
    poly(pd, [(10, 8), (45, 8), (45, 37), (39, 42), (33, 43), (31, 49), (23, 51), (10, 51)], O_L)
    ellipse(pd, (24, 22, 36, 34), O_HI)
    # negro: lado derecho (oreja + frente)
    poly(pd, [(45, 8), (70, 8), (70, 52), (59, 52), (56, 45), (50, 47), (46, 40), (45, 34)], B_L)
    ellipse(pd, (49, 24, 59, 34), B_HI)
    # manchita naranja bajo el ojo derecho
    ellipse(pd, (46, 44, 54, 50), O_L)
    lay = overlay(lay, patches, sil)

    # interior de orejas
    d = ImageDraw.Draw(lay)
    poly(d, [(27, 37), (24, 22), (27, 20), (35, 33)], P_M)
    poly(d, [(49, 36), (56, 22), (59, 23), (56, 38)], P_M)
    d.line([(25, 22), (26, 30)], fill=P_D)
    d.line([(57, 23), (55, 31)], fill=P_D)

    # hocico blanco
    ellipse(d, (16, 55, 34, 68), W_HI)
    ellipse(d, (34, 57, 50, 66), W_HI)
    poly(d, [(28, 56), (36, 53), (42, 56), (44, 62), (36, 66), (28, 64)], W_HI)

    lay = shade(lay, d=2, l=2, da=70, la=55)

    # ojos feroces
    d = ImageDraw.Draw(lay)
    # ojo izquierdo
    poly(d, [(22, 51), (26, 47), (32, 47), (36, 51), (35, 56), (31, 59), (26, 58), (23, 55)], E_Y)
    poly(d, [(23, 51), (26, 47), (32, 47), (35, 50), (31, 49), (27, 50), (24, 53)], E_O)
    ellipse(d, (28.4, 49.8, 31.2, 57.6), E_D)
    d.point((28, 51), fill="#ffffff")
    d.point((29, 50), fill="#ffffff")
    # ojo derecho
    poly(d, [(40, 50), (45, 46), (51, 47), (55, 51), (53, 56), (48, 59), (43, 58), (40, 54)], E_Y)
    poly(d, [(41, 50), (45, 46), (51, 47), (54, 50), (48, 49), (44, 50), (42, 52)], E_O)
    ellipse(d, (45.2, 49.4, 47.8, 57.2), E_D)
    d.point((43, 51), fill="#ffffff")
    d.point((44, 50), fill="#ffffff")
    # cejas fruncidas
    poly(d, [(21, 45), (27, 45), (36, 49), (35, 51), (27, 48), (21, 48)], OUT)
    poly(d, [(40, 50), (41, 49), (49, 45), (56, 44), (56, 47), (50, 47), (42, 51)], OUT)

    # nariz
    poly(d, [(21, 59), (29, 59), (25, 64)], OUT)
    poly(d, [(23, 60), (27, 60), (25, 62)], P_M)

    # boca abierta (fotograma de "hablar"): fauces, lengua y colmillos
    if mouth_open:
        poly(d, [(25, 64), (32, 62), (39, 64), (37, 70), (32, 74), (26, 70)], "#2a1226")
        poly(d, [(28, 67), (35, 66), (34, 71), (31, 73), (28, 70)], P_L)
        poly(d, [(30, 68), (33, 68), (32, 72), (30, 72)], P_M)
        poly(d, [(25, 64), (27, 64), (26, 68)], "#fffdf5")
        poly(d, [(36, 64), (39, 64), (38, 69), (36, 67)], "#fffdf5")

    return lay


def build_sword():
    lay = new()
    d = ImageDraw.Draw(lay)
    gx, gy = 17.5, 69.5
    tx, ty = 3.0, 108.0
    vx, vy = tx - gx, ty - gy
    ln = math.hypot(vx, vy)
    ux, uy = vx / ln, vy / ln
    px, py = -uy, ux  # perpendicular

    def pt(a, b):  # a = a lo largo de la hoja, b = a lo ancho
        return (gx + ux * a + px * b, gy + uy * a + py * b)

    # hoja (dos facetas)
    poly(d, [pt(1, -5.5), pt(12, -6.8), pt(ln, 0), pt(1, 0)], G_L)
    poly(d, [pt(1, 0), pt(ln, 0), pt(12, 6.8), pt(1, 5.5)], G_S)
    # bisel claro
    poly(d, [pt(1, -5.5), pt(12, -6.8), pt(22, -3.2), pt(15, -2.0), pt(6, -3.4), pt(1, -2.6)], G_HI)
    poly(d, [pt(1, -1.5), pt(16, -1.2), pt(ln - 2, -0.3), pt(ln, 0), pt(1, 0)], G_W)
    # faceta oscura interior
    poly(d, [pt(16, 2.8), pt(ln - 8, 1.0), pt(30, 3.6)], G_D)
    # guarda
    poly(d, [pt(0, -10), pt(4.6, -10), pt(4.6, 10), pt(0, 10)], GOLD)
    d.line([(int(round(pt(1.2, -9)[0])), int(round(pt(1.2, -9)[1]))), (int(round(pt(1.2, 9)[0])), int(round(pt(1.2, 9)[1])))], fill=GOLD_HI)
    poly(d, [pt(0, 10), pt(4.6, 10), pt(4.6, 6.5), pt(0, 6.5)], GOLD_D)
    # gema de la guarda
    ellipse(d, (gx - 2.8, gy - 2.8, gx + 2.8, gy + 2.8), G_HI)
    ellipse(d, (gx - 1.3, gy - 1.3, gx + 1.3, gy + 1.3), G_W)
    # empuñadura hacia el hocico
    poly(d, [pt(-5.5, -2.4), pt(0, -2.4), pt(0, 2.4), pt(-5.5, 2.4)], "#2c2150")
    for a in (-4.2, -2.4):
        d.point((int(round(pt(a, -1)[0])), int(round(pt(a, -1)[1]))), fill="#8a6cff")
    # remate de la empuñadura (oculto en el hocico)
    pxm, pym = pt(-6.0, 0)
    ellipse(d, (pxm - 1.8, pym - 1.8, pxm + 1.8, pym + 1.8), "#2c2150")

    # destellos en la hoja
    for a, b in ((7, -3.5), (18, 1.2), (30, -0.6), (34, 0.6)):
        sx, sy = pt(a, b)
        d.point((int(round(sx)), int(round(sy))), fill=G_W)
    return lay


def crystal_layer(cx, cy, w, h, lean=0.0):
    lay = new()
    d = ImageDraw.Draw(lay)
    T = (cx + lean, cy - h / 2)
    R = (cx + w / 2, cy - h * 0.05)
    B = (cx - lean * 0.4, cy + h / 2)
    L = (cx - w / 2, cy - h * 0.15)
    C = (cx + lean * 0.25, cy - h * 0.18)
    poly(d, [T, L, C], G_HI)
    poly(d, [L, B, C], G_M)
    poly(d, [T, C, R], G_L)
    poly(d, [C, B, R], G_D)
    # línea de luz
    d.line([(int(round(T[0])), int(round(T[1]))), (int(round(C[0])), int(round(C[1])))], fill=G_W)
    d.point((int(round(cx - w * 0.15)), int(round(cy - h * 0.2))), fill=G_W)
    d.point((int(round(cx - w * 0.05)), int(round(cy - h * 0.28))), fill=G_W)
    return lay


def sparkle(d, cx, cy, color="#eaffff", center="#ffffff", arm=2, alpha_dots=True):
    for dx in range(-arm, arm + 1):
        d.point((cx + dx, cy), fill=color)
        d.point((cx, cy + dx), fill=color)
    d.point((cx, cy), fill=center)
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        d.point((cx + dx, cy + dy), fill=color)


def build(mouth_open=False):
    canvas = new()
    canvas = add(canvas, build_tail(), 2)
    canvas = add(canvas, build_far_hind(), 2)
    canvas = add(canvas, build_body(), 2)
    canvas = add(canvas, build_haunch(), 2)
    canvas = add(canvas, build_far_front(), 2)
    canvas = add(canvas, build_near_front(), 2)
    canvas = add(canvas, build_mane(), 2)
    head = build_head(mouth_open=mouth_open)
    canvas = add(canvas, head, 2)

    sword = build_sword()
    canvas = add(canvas, sword, 2)

    # bigotes (encima de todo)
    d = ImageDraw.Draw(canvas)
    for pts in (
        [(16, 58), (4, 54)],
        [(16, 61), (3, 61)],
        [(17, 64), (5, 68)],
    ):
        d.line(pts, fill="#fff6ea")

    # cristales flotantes
    canvas = add(canvas, crystal_layer(90, 20, 10, 17, 1.0), 1)
    canvas = add(canvas, crystal_layer(102, 9, 7, 11, -0.6), 1)
    canvas = add(canvas, crystal_layer(77, 11, 5, 8, 0.4), 1)
    canvas = add(canvas, crystal_layer(10, 44, 5, 8, -0.4), 1)

    # destellos
    d = ImageDraw.Draw(canvas)
    sparkle(d, 100, 22, arm=2)
    sparkle(d, 83, 8, arm=1)
    sparkle(d, 70, 18, arm=1, color="#bff6ff")
    sparkle(d, 112, 34, arm=1, color="#bff6ff")
    return canvas


def make_preview(native):
    scale = 4
    big = native.resize((W * scale, H * scale), Image.Resampling.NEAREST)
    bg = Image.new("RGBA", big.size, (0, 0, 0, 255))
    bd = ImageDraw.Draw(bg)
    # fondo degradado simple + rejilla
    for y in range(big.size[1]):
        t = y / big.size[1]
        c = (int(42 + 18 * (1 - t)), int(52 + 22 * (1 - t)), int(78 + 30 * (1 - t)), 255)
        bd.line([(0, y), (big.size[0], y)], fill=c)
    for x in range(0, big.size[0], 32):
        bd.line([(x, 0), (x, big.size[1])], fill=(255, 255, 255, 10))
    for y in range(0, big.size[1], 32):
        bd.line([(0, y), (big.size[0], y)], fill=(255, 255, 255, 10))
    bg.alpha_composite(big)
    return bg.convert("RGB")


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent.parent / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, mouth_open in (("cat.png", False), ("cat_roar.png", True)):
        native = build(mouth_open=mouth_open)
        print(name, "bbox:", native.getbbox(), "tamaño nativo:", native.size)
        native.save(out_dir / name)
        make_preview(native).save(Path(__file__).resolve().parent / f"preview_{name}")
    print("guardado en:", out_dir)

import io
import math

from PIL import Image, ImageDraw

import config

BASE = (42, 42, 48)


def mix(color: int, t: float) -> tuple[int, int, int]:
    r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
    return tuple(int(c * t + bb * (1 - t)) for c, bb in zip((r, g, b), BASE))


def shade(rgb: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * k))) for c in rgb)


def _star(cx, cy, r):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def pogon_png(color: int, rank: str, size: int = 256) -> bytes:
    S = 4 * size
    k = S / 100
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rgb = mix(color, config.RANK_SHADE[rank])
    body = [(22, 94), (22, 32), (50, 6), (78, 32), (78, 94)]
    d.polygon([(x * k, y * k) for x, y in body], fill=rgb + (255,))
    d.polygon([(x * k, y * k) for x, y in [(50, 6), (78, 32), (78, 94), (50, 94)]], fill=shade(rgb, 0.86) + (255,))
    r = 6 * k
    d.ellipse([50 * k - r, 30 * k - r, 50 * k + r, 30 * k + r], fill=shade(rgb, 0.62) + (255,))
    n = config.RANK_STARS[rank]
    white = (255, 255, 255, 235)
    if n:
        ys = {3: [46, 65, 84], 2: [54, 74], 1: [62]}[n]
        for y in ys:
            d.polygon([(x * k, yy * k) for x, yy in _star(50, y, 9.5)], fill=white)
    else:
        d.rounded_rectangle([32 * k, 70 * k, 68 * k, 77 * k], radius=2 * k, fill=white)
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()

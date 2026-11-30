"""NEO 앱 아이콘: 짙은 남색 스퀘어클 위에 빛나는 그라데이션 구슬 + 궤도."""
import math, sys
from PIL import Image, ImageDraw, ImageFilter, ImageChops

S = 1024
out = sys.argv[1] if len(sys.argv) > 1 else "icon_1024.png"


def squircle(size, n=5.0):
    pts = []
    for i in range(720):
        t = 2 * math.pi * i / 720
        c, s = math.cos(t), math.sin(t)
        pts.append((size / 2 + abs(c) ** (2 / n) * (1 if c >= 0 else -1) * size / 2,
                    size / 2 + abs(s) ** (2 / n) * (1 if s >= 0 else -1) * size / 2))
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m


def lerp(a, b, k):
    return tuple(int(a[i] * (1 - k) + b[i] * k) for i in range(3))


canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
body = 824
off = (S - body) // 2
sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
sh.paste((10, 5, 40, 120), (off, off + 16), squircle(body))
canvas = Image.alpha_composite(canvas, sh.filter(ImageFilter.GaussianBlur(20)))

# 배경: 깊은 남색 → 보라 세로 그라데이션
bg = Image.new("RGBA", (body, body))
dr = ImageDraw.Draw(bg)
for y in range(body):
    dr.line([(0, y), (body, y)], fill=lerp((22, 20, 48), (44, 24, 82), y / body) + (255,))
# 구슬 뒤 빛 번짐
glow = Image.new("RGBA", (body, body), (0, 0, 0, 0))
ImageDraw.Draw(glow).ellipse((body * .18, body * .18, body * .82, body * .82), fill=(140, 110, 255, 150))
bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(90)))
layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
layer.paste(bg, (off, off), squircle(body))
canvas = Image.alpha_composite(canvas, layer)

# 구슬: 각도에 따라 색이 도는 그라데이션 (남보라 → 보라 → 분홍 → 하늘)
R = 230
cx = cy = S // 2
stops = [(0, (94, 92, 230)), (.33, (191, 90, 242)), (.6, (255, 111, 181)), (.82, (64, 200, 224)), (1, (94, 92, 230))]
orb = Image.new("RGBA", (S, S), (0, 0, 0, 0))
px = orb.load()
for y in range(cy - R, cy + R):
    for x in range(cx - R, cx + R):
        dx, dy = x - cx, y - cy
        r = math.hypot(dx, dy)
        if r > R:
            continue
        a = (math.atan2(dy, dx) / (2 * math.pi) + .5 + .58) % 1
        for (k0, c0), (k1, c1) in zip(stops, stops[1:]):
            if k0 <= a <= k1:
                col = lerp(c0, c1, (a - k0) / (k1 - k0))
                break
        # 입체감: 왼쪽 위 하이라이트, 오른쪽 아래 그늘
        hl = max(0, 1 - math.hypot(dx + R * .38, dy + R * .42) / (R * .9))
        shade = max(0, (dx + dy) / (2 * R)) * .35
        col = tuple(min(255, int(c * (1 - shade) + 255 * hl * .75)) for c in col)
        edge = min(1, (R - r) / 2.5)
        px[x, y] = col + (int(255 * edge),)
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).ellipse((cx - R + 1, cy - R + 1, cx + R - 1, cy + R - 1), fill=255)
soft = orb.filter(ImageFilter.GaussianBlur(22))          # 색 경계·중심 꼭짓점을 부드럽게
orb = Image.new("RGBA", (S, S), (0, 0, 0, 0)); orb.paste(soft, (0, 0), mask.filter(ImageFilter.GaussianBlur(1.2)))
halo = orb.filter(ImageFilter.GaussianBlur(40))
canvas = Image.alpha_composite(canvas, halo)
canvas = Image.alpha_composite(canvas, orb)

# 궤도 링 (기울어진 타원) — 앞쪽 반만 구슬 위에
ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(ring).ellipse((cx - 340, cy - 92, cx + 340, cy + 92), outline=(255, 255, 255, 210), width=14)
ring = ring.rotate(-22, resample=Image.BICUBIC, center=(cx, cy))
front = Image.new("L", (S, S), 0)
ImageDraw.Draw(front).rectangle((0, cy, S, S), fill=255)
front = front.rotate(-22, resample=Image.BICUBIC, center=(cx, cy))
back = ImageChops.subtract(ring.split()[3], front)
ring_back = ring.copy(); ring_back.putalpha(ImageChops.multiply(back, Image.new("L", (S, S), 110)))
ring_front = ring.copy(); ring_front.putalpha(ImageChops.multiply(ring.split()[3], front))
under = Image.alpha_composite(Image.new("RGBA", (S, S), (0, 0, 0, 0)), ring_back)
canvas = Image.alpha_composite(canvas, ring_front)
# 작은 위성 점
ImageDraw.Draw(canvas).ellipse((cx + 268 - 26, cy - 150 - 26, cx + 268 + 26, cy - 150 + 26), fill=(255, 255, 255, 240))
canvas.save(out)
print(out)

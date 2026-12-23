"""将平台原创「多分支汇流协同徽标」超采样渲染为多分辨率 Windows app.ico。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 32,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def build_app_icon(output_path: Path) -> None:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    bg = (24, 24, 27, 255)      # #18181b
    fg = (250, 250, 250, 255)   # #fafafa

    # 圆角底块 (rx=16/64 -> 128/512)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=128, fill=bg)

    # 与 web/public/icon.svg 相同坐标系：translate(8,8) scale(2) in 64x64 -> 映射到 512x512
    factor = size / 64.0

    def map_pt(vx: float, vy: float) -> tuple[float, float]:
        return ((8.0 + vx * 2.0) * factor, (8.0 + vy * 2.0) * factor)

    stroke_curve = max(2, round(1.9 * 2.0 * factor))
    stroke_ring = max(2, round(1.8 * 2.0 * factor))

    # 左侧汇流曲线
    left_pts = [map_pt(6.25, 8.5)] + [
        map_pt(x, y)
        for x, y in _cubic_bezier((6.25, 10.0), (6.25, 12.6), (8.3, 13.7), (12.0, 14.3))
    ]
    draw.line(left_pts, fill=fg, width=stroke_curve, joint="curve")

    # 右侧汇流曲线
    right_pts = [map_pt(17.75, 8.5)] + [
        map_pt(x, y)
        for x, y in _cubic_bezier((17.75, 10.0), (17.75, 12.6), (15.7, 13.7), (12.0, 14.3))
    ]
    draw.line(right_pts, fill=fg, width=stroke_curve, joint="curve")

    # 中央主干竖线
    draw.line([map_pt(12.0, 7.25), map_pt(12.0, 16.6)], fill=fg, width=stroke_curve)

    # 左、右空心节点
    for cx, cy, r in ((6.25, 6.25, 2.15), (17.75, 6.25, 2.15)):
        px, py = map_pt(cx, cy)
        pr = r * 2.0 * factor
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=bg, outline=fg, width=stroke_ring)

    # 中央与底部实心节点
    for cx, cy, r in ((12.0, 5.1, 2.15), (12.0, 18.6, 2.3)):
        px, py = map_pt(cx, cy)
        pr = r * 2.0 * factor
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=fg)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(output_path, format="ICO", sizes=sizes)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "app.ico"
    build_app_icon(out)
    print(f"ICON_GENERATED={out}")

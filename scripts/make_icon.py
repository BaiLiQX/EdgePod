"""生成多分辨率现代风格 Windows 应用图标（assets/app.ico，纯标准库，无外部依赖）。"""

from __future__ import annotations

import math
from pathlib import Path
import struct
import zlib


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_rgba_png(width: int, height: int, rgba: bytes) -> bytes:
    rows = []
    stride = width * 4
    for y in range(height):
        rows.append(b"\x00" + rgba[y * stride : (y + 1) * stride])
    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, 9))
        + _png_chunk(b"IEND", b"")
    )


def _sdf_rounded_box(px: float, py: float, cx: float, cy: float, hx: float, hy: float, r: float) -> float:
    qx = abs(px - cx) - hx + r
    qy = abs(py - cy) - hy + r
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r


def _blend(dst: tuple[float, float, float, float], src: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    sr, sg, sb, sa = src
    dr, dg, db, da = dst
    out_a = sa + da * (1.0 - sa)
    if out_a <= 1e-6:
        return (0.0, 0.0, 0.0, 0.0)
    out_r = (sr * sa + dr * da * (1.0 - sa)) / out_a
    out_g = (sg * sa + dg * da * (1.0 - sa)) / out_a
    out_b = (sb * sa + db * da * (1.0 - sa)) / out_a
    return (out_r, out_g, out_b, out_a)


def _render_icon_rgba(size: int) -> bytes:
    buf = bytearray(size * size * 4)
    aa = 1.35 / size

    for y in range(size):
        ny = (y + 0.5) / size
        for x in range(size):
            nx = (x + 0.5) / size
            col = (0.0, 0.0, 0.0, 0.0)

            # 1) 圆角渐变底板（微软蓝 -> 翡翠青，Win11 Fluent 风格）
            d_bg = _sdf_rounded_box(nx, ny, 0.5, 0.5, 0.44, 0.44, 0.19)
            a_bg = max(0.0, min(1.0, 0.5 - d_bg / aa))
            if a_bg > 0.0:
                t = max(0.0, min(1.0, (nx * 0.55 + ny * 0.65 - 0.1)))
                r = 0.02 + 0.06 * t
                g = 0.44 + 0.36 * t
                b = 0.88 - 0.14 * t
                # 顶部微高光
                glow = max(0.0, 1.0 - math.hypot(nx - 0.32, ny - 0.22) * 1.65)
                r = min(1.0, r + glow * 0.18)
                g = min(1.0, g + glow * 0.18)
                b = min(1.0, b + glow * 0.12)
                col = _blend(col, (r, g, b, a_bg))

            # 2) 后层多配置卡片（半透明浅白，体现“多配置隔离”）
            d_back = _sdf_rounded_box(nx, ny, 0.58, 0.37, 0.21, 0.15, 0.055)
            a_back = max(0.0, min(1.0, 0.5 - d_back / aa)) * 0.48
            if a_back > 0.0:
                col = _blend(col, (1.0, 1.0, 1.0, a_back))

            # 3) 中层配置卡片
            d_mid = _sdf_rounded_box(nx, ny, 0.50, 0.49, 0.23, 0.16, 0.06)
            a_mid = max(0.0, min(1.0, 0.5 - d_mid / aa)) * 0.72
            if a_mid > 0.0:
                col = _blend(col, (0.95, 0.98, 1.0, a_mid))

            # 4) 前层主配置卡片（纯白）
            d_front = _sdf_rounded_box(nx, ny, 0.43, 0.61, 0.24, 0.17, 0.065)
            a_front = max(0.0, min(1.0, 0.5 - d_front / aa)) * 0.98
            if a_front > 0.0:
                col = _blend(col, (1.0, 1.0, 1.0, a_front))

            # 5) 前层卡片上的运行状态绿点 + 简洁横条
            d_dot = math.hypot(nx - 0.29, ny - 0.61) - 0.055
            a_dot = max(0.0, min(1.0, 0.5 - d_dot / aa))
            if a_dot > 0.0:
                col = _blend(col, (0.09, 0.66, 0.34, a_dot))

            d_bar1 = _sdf_rounded_box(nx, ny, 0.49, 0.57, 0.11, 0.025, 0.022)
            a_bar1 = max(0.0, min(1.0, 0.5 - d_bar1 / aa))
            if a_bar1 > 0.0:
                col = _blend(col, (0.04, 0.42, 0.78, a_bar1))

            d_bar2 = _sdf_rounded_box(nx, ny, 0.455, 0.65, 0.075, 0.022, 0.02)
            a_bar2 = max(0.0, min(1.0, 0.5 - d_bar2 / aa))
            if a_bar2 > 0.0:
                col = _blend(col, (0.36, 0.63, 0.86, a_bar2))

            idx = (y * size + x) * 4
            buf[idx] = int(max(0, min(255, round(col[0] * 255))))
            buf[idx + 1] = int(max(0, min(255, round(col[1] * 255))))
            buf[idx + 2] = int(max(0, min(255, round(col[2] * 255))))
            buf[idx + 3] = int(max(0, min(255, round(col[3] * 255))))

    return bytes(buf)


def _render_pod_edge_rgba(size: int) -> bytes:
    """渲染 EdgePod 隔离浏览器窗口专用图标（紫罗兰-靛蓝渐变隔离舱，一眼区别于原生 Edge）。"""
    buf = bytearray(size * size * 4)
    aa = 1.35 / size

    for y in range(size):
        ny = (y + 0.5) / size
        for x in range(size):
            nx = (x + 0.5) / size
            col = (0.0, 0.0, 0.0, 0.0)

            # 1) 紫罗兰 -> 靛蓝 -> 珊瑚紫圆角底板（与原生 Edge 蓝绿漩涡强对比）
            d_bg = _sdf_rounded_box(nx, ny, 0.5, 0.5, 0.44, 0.44, 0.21)
            a_bg = max(0.0, min(1.0, 0.5 - d_bg / aa))
            if a_bg > 0.0:
                t = max(0.0, min(1.0, nx * 0.55 + ny * 0.65 - 0.1))
                r = 0.48 - 0.18 * t
                g = 0.22 + 0.18 * t
                b = 0.92 + 0.03 * t
                glow = max(0.0, 1.0 - math.hypot(nx - 0.30, ny - 0.24) * 1.6)
                r = min(1.0, r + glow * 0.22)
                g = min(1.0, g + glow * 0.16)
                b = min(1.0, b + glow * 0.08)
                col = _blend(col, (r, g, b, a_bg))

            # 2) 外层白色“隔离舱”双环边框
            d_outer = _sdf_rounded_box(nx, ny, 0.5, 0.5, 0.31, 0.31, 0.14)
            d_inner = _sdf_rounded_box(nx, ny, 0.5, 0.5, 0.24, 0.24, 0.10)
            a_ring = max(0.0, min(1.0, 0.5 - d_outer / aa)) * (
                1.0 - max(0.0, min(1.0, 0.5 - d_inner / aa))
            )
            if a_ring > 0.0:
                col = _blend(col, (1.0, 1.0, 1.0, a_ring * 0.94))

            # 3) 中央简洁“舱内浏览器”白色小窗口块
            d_pod = _sdf_rounded_box(nx, ny, 0.5, 0.52, 0.16, 0.13, 0.055)
            a_pod = max(0.0, min(1.0, 0.5 - d_pod / aa))
            if a_pod > 0.0:
                col = _blend(col, (0.98, 0.98, 1.0, a_pod * 0.96))

            # 4) 右上角青绿/琥珀高辨识度活跃角标圆点
            d_badge_bg = math.hypot(nx - 0.74, ny - 0.26) - 0.13
            a_badge_bg = max(0.0, min(1.0, 0.5 - d_badge_bg / aa))
            if a_badge_bg > 0.0:
                col = _blend(col, (0.14, 0.82, 0.62, a_badge_bg))

            d_badge_core = math.hypot(nx - 0.74, ny - 0.26) - 0.055
            a_badge_core = max(0.0, min(1.0, 0.5 - d_badge_core / aa))
            if a_badge_core > 0.0:
                col = _blend(col, (1.0, 1.0, 1.0, a_badge_core * 0.95))

            idx = (y * size + x) * 4
            buf[idx] = int(max(0, min(255, round(col[0] * 255))))
            buf[idx + 1] = int(max(0, min(255, round(col[1] * 255))))
            buf[idx + 2] = int(max(0, min(255, round(col[2] * 255))))
            buf[idx + 3] = int(max(0, min(255, round(col[3] * 255))))

    return bytes(buf)


def build_ico(
    output_path: Path,
    sizes: tuple[int, ...] = (16, 32, 48, 64, 256),
    renderer=_render_icon_rgba,
) -> Path:
    images: list[tuple[int, bytes]] = []
    for sz in sizes:
        rgba = renderer(sz)
        images.append((sz, _encode_rgba_png(sz, sz, rgba)))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(images))
    entries = bytearray()
    offset = 6 + 16 * len(images)
    payload = bytearray()

    for sz, png_bytes in images:
        dim = 0 if sz >= 256 else sz
        entries.extend(
            struct.pack(
                "<BBBBHHII",
                dim,
                dim,
                0,
                0,
                1,
                32,
                len(png_bytes),
                offset,
            )
        )
        offset += len(png_bytes)
        payload.extend(png_bytes)

    output_path.write_bytes(header + bytes(entries) + bytes(payload))
    return output_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    out_app = build_ico(root / "assets" / "app.ico", renderer=_render_icon_rgba)
    out_pod = build_ico(root / "assets" / "pod_edge.ico", renderer=_render_pod_edge_rgba)
    print(f"Generated app icon: {out_app} ({out_app.stat().st_size} bytes)")
    print(f"Generated pod icon: {out_pod} ({out_pod.stat().st_size} bytes)")

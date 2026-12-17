# -*- coding: utf-8 -*-
"""产线：GIF（逐帧用 PIL 绘制，不依赖 SVG 栅格化）。

用法: python build_gif.py <config.json> [--fps 8] [--width 1000]

配置与 build_overlay_svg.py 同构。底图两种来源：
  base_png  —— 原图叠加（位图）
  boxes     —— 矢量重绘底图（自动渲染成位图，风格由 style 决定）
"""
import argparse
import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overlay_frames import fit, phase_at, render_frame, render_vector_base, validate_config  # noqa: E402


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--fps", type=int, default=8)
    ap.add_argument("--width", type=int, default=1000)
    a = ap.parse_args()

    cfg = json.load(open(a.config, encoding="utf-8"))
    errs = validate_config(cfg)
    if errs:
        print(json.dumps({"fatal": "配置校验失败", "errors": errs}, ensure_ascii=False, indent=2))
        return 2

    if cfg.get("base_png"):
        base0 = Image.open(cfg["base_png"]).convert("RGB")
        base = fit(base0, a.width)
        scale = base.size[0] / float(base0.size[0])
    else:
        base = fit(render_vector_base(cfg), a.width)
        scale = base.size[0] / float(cfg["canvas"]["w"])

    T = float(cfg.get("duration", 12.0))
    zones = dict(cfg.get("zones", {}))
    for k, v in cfg.get("boxes", {}).items():
        zones.setdefault(k, v)
    phases = cfg["phases"]

    n = int(T * a.fps)
    dt = 1000 / a.fps
    frames = []
    for k in range(n):
        t = k / a.fps
        ph, tail = phase_at(phases, t, T)
        color = hex_rgb((ph or {}).get("color", "#0f8b8d"))
        frac = ((t - float(ph["start"])) / (float(ph["end"]) - float(ph["start"]))
                if ph else 0.0)
        frames.append(render_frame(
            base, zones, [] if tail else (ph or {}).get("zones", []), color,
            "" if tail else (ph or {}).get("caption", ""),
            progress=min(1.0, t / T),
            takeaway=cfg.get("takeaway") if tail else None, scale=scale,
            fx=(None if ph is None else {
                "sweep": (ph.get("sweep") and ph.get("zones")
                          and ph["zones"][0]) or None,
                "arcs": ph.get("arcs"),
                "flow": ph.get("flow"),
                "rows": cfg.get("rows", {}),
                "frac": frac,
                "glyph": ph.get("glyph"),
                "note": cfg.get("note"),
                "footer": cfg.get("footer"),
                "style": cfg.get("style", "S1"),
            }),
        ))

    # 连续相同帧必须合并并把时长累加：PIL 写 GIF 时重复帧只存一份，
    # 不合并的话总时长会从 12s 缩水到几百毫秒。
    import hashlib
    groups = []
    for fr in frames:
        key = hashlib.md5(fr.tobytes()).digest()
        if groups and groups[-1][2] == key:
            groups[-1][1] += dt
        else:
            groups.append([fr, dt, key])

    out = cfg["out_gif"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    uniq = [g[0] for g in groups]
    # GIF 时长是 10ms 粒度：round 后取整到 10ms，避免系统性的截断丢毫秒
    durations = [max(10, int(round(g[1] / 10.0)) * 10) for g in groups]
    uniq[0].save(out, save_all=True, append_images=uniq[1:],
                 duration=durations, loop=0, optimize=True)
    print(json.dumps({"out": out, "frames": len(uniq), "rendered": n,
                      "total_ms": sum(durations), "size": base.size,
                      "bytes": os.path.getsize(out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""配置驱动的动画 SVG 生成器（产线 A 原图叠加 / 产线 B 矢量重绘，共用）。

用法:
    python build_overlay_svg.py <config.json>

配置骨架（全部坐标为最终画布像素）:

{
  "out_svg":  "output/xxx.svg",
  "duration": 12.0,
  "title": "标题（会做 HTML 转义）",
  // —— 产线 A：原图叠加 ——
  "base_png": "output/figNN.png",          // 有底图就是叠加产线
  "image_height": 1100,                     // 可选，缺省 = 底图高
  // —— 产线 B：矢量重绘 ——
  "canvas": {"w": 1230, "h": 660},          // base_png 缺省时必填
  "style": "S1",                            // S1–S4，见 overlay_frames.STYLES
  "boxes": {"mha": [x0,y0,x1,y1], ...},     // 模块框，自动注册为可高亮 zone
  "labels": {"mha": "MHA/GQA", ...},        // 框内文字（居中）
  "label_size": 13,
  // —— 公共 ——
  "zones": {"act": [x0,y0,x1,y1]},          // 额外高亮区
  "phases": [
    {"start":0.3,"end":2.6,"zones":["mha"],"color":"#0f8b8d","caption":"…",
     "sweep": true,                          // 该相位内在 zone 范围横扫一条高亮带
     "arcs":[{"from":[x,y],"to":[x,y],"bend":0.3}],   // 贝塞尔连线，描线生长
     "flow":{"row": 340, "dir":"lr"}}
  ],
  "takeaway": "…", "note": "…", "footer": "…"
}
"""
import base64
import json
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overlay_frames import STYLES, validate_config  # noqa: E402

FONT = "Microsoft YaHei, Noto Sans SC, PingFang SC, Helvetica, sans-serif"
INK, MUTED = "#1f2733", "#6b7785"
STRIP = 150


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _clamp_pair(s, e, T):
    """把 [s,e]/T 夹紧为 (0,1) 内、间隔不小于 0.003 的两点。
    win / win_pts / arcs 的时间窗共用，s=0 或超短相位都不产生非法 keyTimes。"""
    s_t = max(min(s / T, 0.9990), 0.0005)
    e_t = min(e / T, 0.9995)
    if e_t - s_t < 0.0030:
        e_t = min(s_t + 0.0030, 0.9995)
        s_t = max(e_t - 0.0030, 0.0005)
    return s_t, e_t


def win(s, e, T, peak=1.0, base=0.0):
    """时间窗口。保证 0 < 各点 < 1 且严格递增：
    s=0、超短窗口都会产生重复/非法 keyTimes，这里全部夹紧。"""
    s_t, e_t = _clamp_pair(s, e, T)
    kt = [0.0, s_t, s_t + 0.0015, e_t - 0.0015, e_t, 1.0]
    vals = [base, base, peak, peak, base, base]
    return ";".join(f"{v:.4f}" for v in kt), ";".join(f"{v:.3f}" for v in vals)


def est_width(text, fs):
    """粗估文本像素宽：CJK 记 fs，ASCII 记 0.55*fs。"""
    return sum(fs if ord(c) > 0x2E80 else fs * 0.55 for c in str(text))


def win_pts(s, e, T):
    """四点时间窗 0;s;e;1，全部夹紧到 (0,1) 且严格递增。
    sweep/arcs/flow 的位移动画共用，s=0 时不得产生重复的 0。"""
    s_t, e_t = _clamp_pair(s, e, T)
    return f"0;{s_t:.4f};{e_t:.4f};1"


def q_curve_len(x1, y1, cx, cy, x2, y2, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2
        y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2
        pts.append((x, y))
    return sum(((pts[i][0] - pts[i + 1][0]) ** 2 + (pts[i][1] - pts[i + 1][1]) ** 2) ** 0.5
                for i in range(n))


def build(cfg):
    errs = validate_config(cfg)
    if errs:
        raise SystemExit(json.dumps({"fatal": "配置校验失败", "errors": errs},
                                    ensure_ascii=False, indent=2))

    boxes = dict(cfg.get("boxes", {}))
    zones = dict(cfg.get("zones", {}))
    for k, v in boxes.items():
        zones.setdefault(k, v)
    labels = cfg.get("labels", {})
    phases = cfg["phases"]
    T = float(cfg.get("duration", 12.0))
    style = STYLES.get(cfg.get("style", "S1"), STYLES["S1"])

    base_png = cfg.get("base_png")
    if base_png:
        from PIL import Image
        W, H_IMG = Image.open(base_png).size
        if cfg.get("image_height"):
            H_IMG = int(cfg["image_height"])
        with open(base_png, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        parts = [f'<image x="0" y="0" width="{W}" height="{H_IMG}" '
                 f'xlink:href="data:image/png;base64,{b64}"/>']
    else:
        W = int(cfg["canvas"]["w"])
        H_IMG = int(cfg["canvas"]["h"])
        parts = [f'<rect x="0" y="0" width="{W}" height="{H_IMG}" fill="{style["bg"]}"/>']
        base_fs = int(cfg.get("label_size", 13))
        for name, (x0, y0, x1, y1) in boxes.items():
            stroke = (f'stroke="{style["box_stroke"]}" stroke-width="{style["stroke_w"]}"'
                      if style["box_stroke"] else 'stroke="none"')
            parts.append(f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" '
                         f'rx="6" fill="{style["box_fill"]}" {stroke}/>')
            if name in labels:
                # 每个标签独立缩字号（与 render_vector_base 行为一致），防止文字溢出框
                fs = base_fs
                while fs > 8 and est_width(labels[name], fs) > (x1 - x0) - 8:
                    fs -= 1
                parts.append(f'<text x="{(x0+x1)/2:.0f}" y="{(y0+y1)/2+fs*0.36:.0f}" '
                             f'font-family="{FONT}" font-size="{fs}" fill="{style["text"]}" '
                             f'text-anchor="middle">{esc(labels[name])}</text>')

    H = H_IMG + STRIP

    def anim(attr, kt, vals):
        return (f'<animate attributeName="{attr}" values="{vals}" keyTimes="{kt}" '
                f'dur="{T}s" repeatCount="indefinite" calcMode="linear"/>')

    # ---- 相位：高亮环 + 聚光 + 扫描带 + 弧线 + 流动光点 ----
    for ph in phases:
        s, e = float(ph["start"]), float(ph["end"])
        color = ph.get("color", "#0f8b8d")
        for z in ph.get("zones", []):
            x0, y0, x1, y1 = zones[z]
            kt, vals = win(s, e, T, 1.0)
            parts.append(f'<rect class="ov" x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" '
                         f'rx="10" fill="{color}" opacity="0">'
                         f'{anim("opacity", kt, "0;0;0.09;0.09;0;0")}</rect>')
            parts.append(f'<rect class="ov" x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" '
                         f'rx="10" fill="none" stroke="{color}" stroke-width="4" opacity="0">'
                         f'{anim("opacity", kt, vals)}</rect>')

        if ph.get("sweep") and ph.get("zones"):
            x0, y0, x1, y1 = zones[ph["zones"][0]]
            kt, vals = win(s, e, T, 0.18)
            bw = 70
            xa = max(0, x0 - bw)
            xb = max(xa + 1, min(x1, W - bw))   # 不越过画布右缘
            parts.append(f'<rect class="ov" x="0" y="{y0}" width="{bw}" height="{y1-y0}" '
                         f'rx="6" fill="{color}" opacity="0">'
                         f'{anim("x", win_pts(s, e, T), f"{xa:.0f};{xa:.0f};{xb:.0f};{xb:.0f}")}'
                         f'{anim("opacity", kt, vals)}</rect>')

        for arc in ph.get("arcs", []):
            x1, y1 = arc["from"]
            x2, y2 = arc["to"]
            bend = float(arc.get("bend", 0.3))
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            dx, dy = x2 - x1, y2 - y1
            cx = mx - dy * bend
            cy = my + dx * bend
            L = q_curve_len(x1, y1, cx, cy, x2, y2)
            # 与 win()/win_pts() 共用同一套夹紧逻辑
            s_t, e_t = _clamp_pair(s, e, T)
            mid_t = s_t + (e_t - s_t) * 0.5
            grow_kt = f"0;{s_t:.4f};{mid_t:.4f};1"
            parts.append(f'<path class="ov" d="M {x1} {y1} Q {cx:.0f} {cy:.0f} {x2} {y2}" '
                         f'fill="none" stroke="{arc.get("color", color)}" '
                         f'stroke-width="{arc.get("width", 2.2)}" stroke-linecap="round" '
                         f'stroke-dasharray="{L:.0f}" stroke-dashoffset="{L:.0f}" opacity="0">'
                         f'{anim("stroke-dashoffset", grow_kt, f"{L:.0f};{L:.0f};0;0")}'
                         f'{anim("opacity", *win(s, e, T, 1.0))}</path>')

        flow = ph.get("flow")
        if flow:
            s2, e2 = s, e
            y = cfg["rows"][flow["row"]]
            for k in range(int(flow.get("count", 3))):
                ss = s2 + 0.25 * k
                if ss >= e2:
                    break  # 相位太短、光点太多时，后面的光点没有可动画窗口
                ee = min(e2, ss + (e2 - s2) * 0.75)
                xa, xb = (int(W * 0.82), int(W * 0.12)) if flow.get("dir") == "rl" \
                    else (int(W * 0.12), int(W * 0.82))
                kt2, vals2 = win(ss, ee, T, 0.9, 0.0)
                ktx = win_pts(ss, ee, T)
                parts.append(f'<circle class="ov" cy="{y}" r="9" fill="{color}" opacity="0">'
                             f'{anim("cx", ktx, f"{xa};{xa};{xb};{xb}")}'
                             f'{anim("opacity", kt2, vals2)}</circle>')

    # ---- 字幕条（字号自适应，超宽自动缩小）----
    cap_fs = 23
    longest = max((len(str(p.get("caption", ""))) for p in phases), default=0)
    longest = max(longest, len(str(cfg.get("takeaway", ""))))
    while cap_fs > 12 and est_width("一" * longest, cap_fs) > W - 80:
        cap_fs -= 1
    parts.append(f'<rect x="0" y="{H_IMG}" width="{W}" height="{STRIP}" fill="{style["bg"]}"/>')
    parts.append(f'<line x1="40" y1="{H_IMG}" x2="{W-40}" y2="{H_IMG}" stroke="#e2e7ee" stroke-width="1.5"/>')
    for ph in phases:
        s, e = float(ph["start"]), float(ph["end"])
        color = ph.get("color", "#0f8b8d")
        kt, vals = win(s, e, T, 1.0)
        if ph.get("glyph") and \
                (W / 2 - est_width(ph.get("caption", ""), cap_fs) / 2) > 100:
            parts.append(f'<text x="86" y="{H_IMG+50}" font-family="{FONT}" font-size="26" fill="{color}" '
                         f'font-weight="bold" text-anchor="middle" opacity="0">{esc(ph["glyph"])}'
                         f'{anim("opacity", kt, vals)}</text>')
        parts.append(f'<text x="{W/2:.0f}" y="{H_IMG+50}" font-family="{FONT}" font-size="{cap_fs}" fill="{color}" '
                     f'font-weight="bold" text-anchor="middle" opacity="0">{esc(ph.get("caption", ""))}'
                     f'{anim("opacity", kt, vals)}</text>')
    if cfg.get("takeaway"):
        kt, vals = win(float(phases[-1]["end"]), T, T, 1.0)
        parts.append(f'<text x="{W/2:.0f}" y="{H_IMG+50}" font-family="{FONT}" font-size="{cap_fs}" fill="{style["text"]}" '
                     f'font-weight="bold" text-anchor="middle" opacity="0">{esc(cfg["takeaway"])}'
                     f'{anim("opacity", kt, vals)}</text>')
    if cfg.get("note"):
        parts.append(f'<text x="{W/2:.0f}" y="{H_IMG+86}" font-family="{FONT}" font-size="16" fill="{MUTED}" '
                     f'text-anchor="middle">{esc(cfg["note"])}</text>')
    if cfg.get("footer"):
        parts.append(f'<text x="{W-40}" y="{H_IMG+140}" font-family="{FONT}" font-size="14" fill="{MUTED}" '
                     f'text-anchor="end">{esc(cfg["footer"])}</text>')

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
           f'<title>{esc(cfg.get("title", "论文配图动画"))}</title>\n'
           + "\n".join(parts) + "\n</svg>")
    out = cfg["out_svg"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg)
    ET.fromstring(svg)
    return out, os.path.getsize(out), len(parts)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("用法: python build_overlay_svg.py <config.json>")
    o, size, n = build(json.load(open(sys.argv[1], encoding="utf-8")))
    print(json.dumps({"out": o, "bytes": size, "elements": n}, ensure_ascii=False))

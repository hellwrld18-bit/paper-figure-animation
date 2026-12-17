# -*- coding: utf-8 -*-
"""产线共享：风格预设、配置校验、矢量底图、帧渲染（SVG / GIF / PPTX 共用）。

坐标一律用最终画布像素。字体优先中文 TrueType。
"""
import os

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]
STRIP = 150          # 字幕条高度（与 build_overlay_svg.py 保持一致）

# 风格预设：与 references/style-presets.md 的 S1–S4 对应。
# 注意：生成器目前只实现 bg / box_fill / box_stroke / text 四项；
# 手册中的箭头样式、发光、马克笔底纹是手工绘制的指导，不是生成器功能。
STYLES = {
    "S1": {"name": "学术线稿", "bg": "#ffffff", "box_fill": "#ffffff",
           "box_stroke": "#3a4453", "stroke_w": 1.6, "text": "#1f2733"},
    "S2": {"name": "极简扁平", "bg": "#ffffff", "box_fill": "#eef2f7",
           "box_stroke": None, "stroke_w": 0, "text": "#111827"},
    "S3": {"name": "深色科技", "bg": "#0f1420", "box_fill": "#171e2e",
           "box_stroke": "#2b3648", "stroke_w": 1.4, "text": "#e6ebf5"},
    "S4": {"name": "教学白板", "bg": "#fbfaf6", "box_fill": "#fbfaf6",
           "box_stroke": "#2f2f2f", "stroke_w": 2.0, "text": "#22252b"},
}

PHASE_KEYS = {"start", "end", "zones", "color", "caption", "sweep", "arcs", "flow", "glyph"}

_FONT_CACHE = {}


def load_font(size):
    key = int(size)
    if key not in _FONT_CACHE:
        for p in FONT_CANDIDATES:
            try:
                _FONT_CACHE[key] = ImageFont.truetype(p, key)
                break
            except Exception:
                continue
        else:
            _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


def hex_rgb(h):
    h = str(h).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def fit(im, max_w):
    if im.size[0] <= max_w:
        return im
    w, h = im.size
    return im.resize((max_w, int(h * max_w / w)), Image.LANCZOS)


def validate_config(cfg):
    """配置 schema 校验：返回错误列表（空 = 通过）。所有生成器共用。"""
    errs = []
    if "base_png" not in cfg and "boxes" not in cfg:
        errs.append("缺少 base_png 或 boxes（二者必居其一）")
    phases = cfg.get("phases")
    if not phases:
        return errs + ["phases 为空"]
    T = float(cfg.get("duration", 12.0))
    if T <= 0:
        errs.append(f"duration 必须为正数（当前 {T}）")
    known_zones = dict(cfg.get("zones", {}))
    for k, v in cfg.get("boxes", {}).items():
        known_zones.setdefault(k, v)
    prev_end = None
    for i, ph in enumerate(phases):
        try:
            s, e = float(ph["start"]), float(ph["end"])
        except (KeyError, TypeError, ValueError):
            errs.append(f"phase[{i}] 缺 start/end 或不是数值")
            continue
        if s < 0 or e <= s:
            errs.append(f"phase[{i}] 时间非法: [{s}, {e}]")
        if T <= 0 or e > T + 1e-9:
            errs.append(f"phase[{i}] end={e} 超出 duration={T}")
        if prev_end is not None and s < prev_end:
            errs.append(f"phase[{i}] start={s} 与前一相位重叠或乱序")
        prev_end = e
        cap = str(ph.get("caption", ""))
        if len(cap) > 24:
            errs.append(f"phase[{i}] 字幕超过 24 字（{len(cap)}）: {cap[:12]}…")
        unknown = set(ph) - PHASE_KEYS
        if unknown:
            errs.append(f"phase[{i}] 未知字段 {sorted(unknown)}（拼错会被静默忽略）")
        missing = [z for z in (ph.get("zones") or []) if z not in known_zones]
        if not ph.get("zones"):
            errs.append(f"phase[{i}] 缺 zones")
        if missing:
            errs.append(f"phase[{i}] 引用了不存在的 zone: {missing}")
        flow = ph.get("flow")
        if flow:
            if "row" not in flow:
                errs.append(f"phase[{i}] flow 缺 row")
            elif flow["row"] not in (cfg.get("rows") or {}):
                errs.append(f"phase[{i}] flow.row={flow['row']!r} 不在 rows 里")
        for j, arc in enumerate(ph.get("arcs") or []):
            if (not isinstance(arc, dict) or len(arc.get("from", ())) != 2
                    or len(arc.get("to", ())) != 2):
                errs.append(f"phase[{i}] arcs[{j}] 缺 from/to 或坐标不是二元组")
    _cfg_base_errors(cfg, errs)
    return errs


def _cfg_base_errors(cfg, errs):
    """base_png / canvas / style 的补充校验（在 phases 校验之外独立做）。"""
    if cfg.get("base_png"):
        if not os.path.isfile(cfg["base_png"]):
            errs.append(f"base_png 不存在: {cfg['base_png']}")
    else:
        canvas = cfg.get("canvas") or {}
        if not (isinstance(canvas.get("w"), (int, float)) and canvas["w"] > 0
                and isinstance(canvas.get("h"), (int, float)) and canvas["h"] > 0):
            errs.append("矢量重绘需要 canvas.w / canvas.h 为正数")
    if cfg.get("style") and cfg["style"] not in STYLES:
        errs.append(f"未知风格 {cfg['style']!r}（可选 {sorted(STYLES)}）")
    for src in ("zones", "boxes"):
        for name, box in (cfg.get(src) or {}).items():
            try:
                x0, y0, x1, y1 = box
                if x1 <= x0 or y1 <= y0:
                    errs.append(f"{src}[{name}] 坐标非法（x1<=x0 或 y1<=y0）")
            except (TypeError, ValueError):
                errs.append(f"{src}[{name}] 不是 [x0,y0,x1,y1] 四元组")


def phase_at(phases, t, duration):
    """返回 (phase, is_tail)。首相位之前与相位间隙返回 (None, False)：
    语义是"干净底图"，绝不回退到最后一相位。"""
    for ph in phases:
        if ph["start"] <= t < ph["end"]:
            return ph, False
    if phases and t >= phases[-1]["end"]:
        return phases[-1], True
    return None, False


def render_vector_base(cfg):
    """产线 B 的矢量底图 → PIL（供 GIF / PPTX 等需要位图的形态使用）。"""
    style = STYLES.get(cfg.get("style", "S1"), STYLES["S1"])
    W, H = int(cfg["canvas"]["w"]), int(cfg["canvas"]["h"])
    img = Image.new("RGB", (W, H), style["bg"])
    d = ImageDraw.Draw(img)
    base_fs = int(cfg.get("label_size", 13))
    for name, (x0, y0, x1, y1) in cfg.get("boxes", {}).items():
        sw = int(style["stroke_w"]) or 1
        d.rectangle([x0, y0, x1, y1], fill=style["box_fill"],
                    outline=style["box_stroke"] or style["box_fill"], width=max(1, sw))
        lab = cfg.get("labels", {}).get(name)
        if lab:
            # 每个标签独立缩字号（在循环内重置），保证两个路径行为一致
            fs = base_fs
            f = load_font(fs)
            try:
                while f.getlength(str(lab)) > (x1 - x0) - 8 and fs > 8:
                    fs -= 1
                    f = load_font(fs)
            except Exception:
                pass
            d.text(((x0 + x1) / 2 - d.textlength(str(lab), font=f) / 2,
                    (y0 + y1) / 2 - fs / 2 - 1), str(lab),
                   fill=style["text"], font=f)
    return img


def _arc_points(x1, y1, cx, cy, x2, y2, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append(((1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2,
                    (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2))
    return pts


def render_frame(base, zones, active, color, caption, progress, takeaway=None,
                 scale=1.0, fx=None):
    """base: PIL 原图；返回新图（底图 + 高亮 + 动画原语 + 字幕条）。

    active 为 None/[] 时不画环（干净底图）。fx 为动画原语包：
      {"sweep": zone名, "arcs": [...], "flow": {...}, "rows": {...}, "frac": 0..1}
    sweep/arcs/flow 与 SVG 产线同一套时间语义（扫描随相位推进、弧线前半段生长、
    光点带 0.75 相位滞差），保证"同一配置、换形态不丢动画"。
    """
    W, H = base.size
    H2 = H + STRIP
    canvas = base.convert("RGB").copy()
    layer = Image.new("RGBA", (W, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    for name in (active or []):
        x0, y0, x1, y1 = [v * scale for v in zones[name]]
        d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=color + (26,))
        d.rounded_rectangle([x0, y0, x1, y1], radius=10, outline=color + (235,), width=4)

    if fx:
        frac = float(fx.get("frac") or 0.0)
        # 扫描带
        if fx.get("sweep"):
            zx0, zy0, zx1, zy1 = [v * scale for v in zones[fx["sweep"]]]
            bw = max(8.0, 70 * scale)
            bx = zx0 - bw + frac * (zx1 - zx0 + bw)
            bx = min(bx, zx1 - 2, W - bw)   # 不越过画布右缘
            d.rounded_rectangle([bx, zy0, bx + bw, zy1], radius=8 * scale, fill=color + (38,))
            d.line([bx + bw, zy0, bx + bw, zy1], fill=color + (200,), width=2)
        # 弧线：前半相位描线生长
        for arc in (fx.get("arcs") or []):
            ax1, ay1 = [v * scale for v in arc["from"]]
            ax2, ay2 = [v * scale for v in arc["to"]]
            bend = float(arc.get("bend", 0.3))
            mx, my = (ax1 + ax2) / 2, (ay1 + ay2) / 2
            acx = mx - (ay2 - ay1) * bend
            acy = my + (ax2 - ax1) * bend
            pts = _arc_points(ax1, ay1, acx, acy, ax2, ay2)
            cut = max(1, int(len(pts) * min(1.0, frac / 0.5)))
            a_col = hex_rgb(arc.get("color", "#000000")) if arc.get("color") else color
            a_w = max(2, int(float(arc.get("width", 2.2)) * scale))
            d.line(pts[:cut], fill=a_col + (255,), width=a_w)
        # 流动光点
        flow = fx.get("flow")
        if flow:
            row = fx.get("rows", {}).get(flow.get("row"))
            if row is not None:
                xa, xb = ((W * 0.82, W * 0.12) if flow.get("dir") == "rl"
                          else (W * 0.12, W * 0.82))
                for j in range(int(flow.get("count", 3))):
                    f = max(0.0, min(1.0, (frac - 0.25 * j) / 0.75))
                    cx = xa + f * (xb - xa)
                    r = max(4, int(9 * scale))
                    d.ellipse([cx - r, row * scale - r, cx + r, row * scale + r],
                              fill=color + (230,))

    # 字幕条（底色/文字色跟随风格预设，S3 深色时不再割裂）
    gx = fx or {}
    style = STYLES.get(gx.get("style", "S1"), STYLES["S1"])
    strip_bg = hex_rgb(style["bg"]) + (255,)
    strip_text = hex_rgb(style["text"])
    d.rectangle([0, H, W, H2], fill=strip_bg)
    d.line([(30, H), (W - 30, H)], fill=(226, 231, 238, 255), width=2)

    # canvas 只有底图高，图层含字幕条 → 先铺到同尺寸再合成
    plate = Image.new("RGBA", (W, H2), (255, 255, 255, 255))
    plate.paste(canvas, (0, 0))
    out = Image.alpha_composite(plate, layer).convert("RGB")
    d2 = ImageDraw.Draw(out)

    # 字幕自适应：超宽就缩字号，不越界（单行，不换行）
    tx = takeaway or caption or ""
    if tx:
        fs = max(16, int(W * 0.017))
        while fs > 11:
            if d2.textlength(tx, font=load_font(fs)) <= W - 80:
                break
            fs -= 1
        f = load_font(fs)
        tw = d2.textlength(tx, font=f)
        fill = strip_text if takeaway else color
        if gx.get("glyph") and (W / 2 - tw / 2) > 100 * scale:
            d2.text((86 * scale - d2.textlength(str(gx["glyph"]), font=f) / 2, H + 26),
                    str(gx["glyph"]), fill=color, font=f)
        d2.text(((W - tw) / 2, H + 26), tx, fill=fill, font=f)
    if gx.get("note"):
        fn = load_font(max(11, int(W * 0.012)))
        d2.text((W / 2 - d2.textlength(str(gx["note"]), font=fn) / 2, H + 66),
                str(gx["note"]), fill=hex_rgb("#6b7785"), font=fn)
    if gx.get("footer"):
        ff = load_font(max(10, int(W * 0.011)))
        d2.text((W - 40 * scale - d2.textlength(str(gx["footer"]), font=ff),
                 H2 - 24), str(gx["footer"]), fill=hex_rgb("#6b7785"), font=ff)
    return out

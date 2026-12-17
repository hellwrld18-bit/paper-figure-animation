# -*- coding: utf-8 -*-
"""通用动画 SVG 自检器：一次写好，所有图复用（不要再每张图手抄一遍检查）。

用法:
    python validate_svg.py <file.svg> [--img-height 1100] [--allow-external]

--img-height: 底图高度。给了就校验叠加层不越出底图区域；缺省按整张画布校验。
退出码 0 = 全部通过。

明确不覆盖（诚实边界）：不渲染像素、不验证 SMIL 在特定阅读器里的播放效果、
不检查字体是否缺字。运行时效果需人工在浏览器确认一次。
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("svg")
    ap.add_argument("--img-height", type=int, default=None)
    ap.add_argument("--allow-external", action="store_true")
    a = ap.parse_args()

    if not os.path.isfile(a.svg):
        print(json.dumps({"fatal": f"不存在: {a.svg}"}, ensure_ascii=False))
        return 2
    raw = open(a.svg, encoding="utf-8").read()
    checks = []

    def add(n, ok, d=""):
        checks.append({"check": n, "pass": bool(ok), "detail": str(d)})

    try:
        root = ET.fromstring(raw)
        add("XML 可解析", root.tag.endswith("svg"), root.tag)
    except Exception as e:
        add("XML 可解析", False, e)
        print(json.dumps({"results": checks}, ensure_ascii=False, indent=2))
        return 1

    m = re.match(r"\s*0\s+0\s+([\d.]+)\s+([\d.]+)", root.get("viewBox", ""))
    add("viewBox 可解析", bool(m), root.get("viewBox", ""))
    W, H = (float(m.group(1)), float(m.group(2))) if m else (0, 0)

    # ---- 图片内嵌：逐个 <image> 检查；矢量重绘产物没有 image 也通过 ----
    images = [e for e in root.iter() if e.tag.split("}")[-1] == "image"]
    external = []
    for im in images:
        href = im.get("{http://www.w3.org/1999/xlink}href") or im.get("href") or ""
        if not href.startswith("data:"):
            external.append(href[:40])
    add("图片全部内嵌（逐个 image 检查）",
        (not external) or a.allow_external,
        f"image={len(images)}, 外部引用={external[:2] if external else '无'}")

    # ---- 事件/脚本：任意 on* 属性 + javascript: URI ----
    # 用标签正则而不是子串：正文里出现 "JavaScript"/"description" 不算 <script> 标签
    add("无 script 标签", re.search(r"<\s*script[\s>]", raw, re.IGNORECASE) is None)
    evt = re.findall(r'\s(on\w+)\s*=', raw, flags=re.IGNORECASE)
    add("无事件属性（任意 on*）", not evt, sorted(set(evt))[:5])
    add("无 javascript: URI", "javascript:" not in raw.lower())
    add("无 CSS keyframes", "@keyframes" not in raw)

    # ---- animate 参数与 keyTimes ----
    ants = [e for e in root.iter() if e.tag.endswith("animate")]
    bad = []
    for e in ants:
        if not e.get("dur") or not e.get("repeatCount"):
            bad.append("missing dur/repeatCount")
        kt, vals = e.get("keyTimes"), e.get("values")
        if kt and vals and len(kt.split(";")) != len(vals.split(";")):
            bad.append(f"len {kt} | {vals}")
        if kt:
            seq = [float(v) for v in kt.split(";")]
            if any(b <= x for x, b in zip(seq, seq[1:])):
                bad.append(f"非递增 {kt}")
            if seq[0] != 0.0 or abs(seq[-1] - 1.0) > 1e-9:
                bad.append(f"端点非 0/1: {kt}")
    add("animate 参数完整且 keyTimes 合法", not bad, bad[:3])
    add("animate 数量合理", 1 <= len(ants) <= 400, len(ants))

    # ---- 静态降级：所有 .ov 元素初始透明（任意标签）----
    ov = [e for e in root.iter() if e.get("class") == "ov"]
    not_static = [e.tag.split("}")[-1] for e in ov if e.get("opacity") != "0"]
    add("叠加层初始透明（任意标签）", not not_static, not_static[:3])

    # ---- 越界：rect/circle/text 全查；动画属性按动画取值范围算 ----
    bounds_h = a.img_height if a.img_height else H

    def anim_range(e, attr, default):
        """取属性 attr 的动画取值列表；无动画则返回 [default]。"""
        for an in e:
            if an.tag.endswith("animate") and an.get("attributeName") == attr:
                try:
                    return [float(v) for v in an.get("values", "").split(";")]
                except ValueError:
                    return [default]
        return [default]

    oob = []
    for e in ov:
        tag = e.tag.split("}")[-1]
        if tag == "rect":
            x, y = float(e.get("x", 0)), float(e.get("y", 0))
            w, h = float(e.get("width", 0)), float(e.get("height", 0))
            xs, ys = anim_range(e, "x", x), anim_range(e, "y", y)
            if min(xs) < 0 or min(ys) < 0 or max(xs) + w > W or max(ys) + h > bounds_h:
                oob.append((tag, x, y))
        elif tag == "circle":
            cx, cy, r2 = float(e.get("cx", 0)), float(e.get("cy", 0)), float(e.get("r", 0))
            cxs, cys = anim_range(e, "cx", cx), anim_range(e, "cy", cy)
            if min(cxs) - r2 < 0 or min(cys) - r2 < 0 or max(cxs) + r2 > W or max(cys) + r2 > bounds_h:
                oob.append((tag, cx, cy))
        elif tag == "text":
            x, y = float(e.get("x", 0)), float(e.get("y", 0))
            if x < 0 or x > W or y < 0 or y > bounds_h:
                oob.append((tag, x, y))
    add("叠加层不越界（rect/circle/text，含动画）", not oob, oob[:3])

    # ---- 字幕条文本：锚点 + 粗估宽度都要在画布内（text-anchor 居中）----
    cap_oob = []

    def _est_w(txt, fs):
        return sum(fs if ord(c) > 0x2E80 else fs * 0.55 for c in txt)

    for e in root.iter():
        if e.tag.split("}")[-1] == "text" and e.get("class") != "ov":
            x, y = float(e.get("x", 0)), float(e.get("y", 0))
            fs = float(e.get("font-size", 16))
            txt = "".join(e.itertext())
            half = _est_w(txt, fs) / 2 if e.get("text-anchor") == "middle" else 0
            if x - half < 0 or x + half > W or y < 0 or y > H:
                cap_oob.append((x, y, txt[:8]))
    add("字幕/静态文本不越界（含粗估宽度）", not cap_oob, cap_oob[:3])

    size = os.path.getsize(a.svg)
    add("体积在可接受范围", size < 8 * 1024 * 1024, f"{size} B")
    failed = [c for c in checks if not c["pass"]]
    print(json.dumps({"file": a.svg, "bytes": size, "canvas": [W, H],
                      "animates": len(ants), "overlay": len(ov),
                      "total": len(checks), "failed": len(failed),
                      "results": checks}, ensure_ascii=False, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

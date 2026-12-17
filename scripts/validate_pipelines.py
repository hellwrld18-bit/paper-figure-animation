# -*- coding: utf-8 -*-
"""通用动图产物自检器（GIF / HTML / PPTX；SVG 请用 validate_svg.py）。

用法:
    python validate_pipelines.py <file>          # 按扩展名自动分派
    python validate_pipelines.py <file> --kind gif|html|pptx

检查项与 validate_svg.py 同口径：能打开、结构齐、关键元素在、无外部依赖。
退出码 0 = 全部通过。
"""
import argparse
import json
import os
import re
import sys


def check_gif(path, expect_s=None):
    from PIL import Image, ImageChops
    checks = []

    def add(n, ok, d=""):
        checks.append({"check": n, "pass": bool(ok), "detail": str(d)})

    im = Image.open(path)
    n = getattr(im, "n_frames", 1)

    # 逐帧读时长求和（PIL 会去重相同帧，帧数少不代表动画短）
    total_ms, k = 0, 0
    try:
        while True:
            im.seek(k)
            total_ms += im.info.get("duration", 0) or 0
            k += 1
    except EOFError:
        pass
    n = max(n, k)
    add("帧数 >= 3", n >= 3, n)
    if expect_s:
        # --duration 给定时按 ±0.5s 校验（GIF 是 10ms 粒度，逐帧累加有误差）
        add(f"总时长 ≈ {expect_s}s（±0.5s）",
            abs(total_ms / 1000 - expect_s) <= 0.5, f"{total_ms}ms / {n}帧")
    else:
        # 未给定时兜底 8s 极简档（同样留容差）
        add("总时长 >= 8 秒（±0.5s 容差）", total_ms >= 7500, f"{total_ms}ms / {n}帧")
    add("宽度 >= 400", im.size[0] >= 400, im.size)
    add("循环播放 loop=0", im.info.get("loop") == 0, im.info.get("loop"))
    add("帧间隔已设置", bool(im.info.get("duration")), im.info.get("duration"))
    frames = []
    for i in sorted({0, n // 2, n - 1}):
        im.seek(i)
        frames.append(im.convert("RGB").copy())
    diffs = [ImageChops.difference(a, b).getbbox() is not None
             for a, b in zip(frames, frames[1:])]
    add("抽样帧之间有变化", any(diffs), diffs)
    add("体积 < 20 MB", os.path.getsize(path) < 20 * 1024 * 1024, os.path.getsize(path))
    return {"kind": "gif", "frames": n, "size": im.size,
            "bytes": os.path.getsize(path), "results": checks}


def check_html(path):
    h = open(path, encoding="utf-8").read()
    checks = []

    def add(n, ok, d=""):
        checks.append({"check": n, "pass": bool(ok), "detail": str(d)})

    add("图片已内嵌（单文件）", "data:image/png;base64," in h)
    add("含播放器脚本", "<script>" in h and "requestAnimationFrame" in h)
    add("相位分组 >= 2", h.count("<g data-ph=") >= 2, h.count("<g data-ph="))
    add("控件齐备", all(k in h for k in ("暂停", "上一相位", "下一相位", "速度")),
        [k for k in ("暂停", "上一相位", "下一相位", "速度") if k not in h])
    add("键盘快捷键", "ArrowLeft" in h and "Space" in h)
    add("无外部依赖", not re.search(r'src=[\'"](?!data:)', h) and "<link" not in h)
    return {"kind": "html", "bytes": os.path.getsize(path), "results": checks}


def check_pptx(path):
    import zipfile
    from pptx import Presentation
    prs = Presentation(path)
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    slides = list(prs.slides)
    pics = [len([s for s in sl.shapes if s.shape_type == 13]) for sl in slides]
    tr = [sl._element.find(f"{P}transition") for sl in slides]
    adv = []
    for t in tr:
        try:
            adv.append(int(t.get("advTm")) if t is not None else None)
        except (TypeError, ValueError):
            adv.append("invalid")
    # 放映循环位于 ppt/presProps.xml 的 p:presentationPr 下（不是 presentation.xml）
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            pres_props = z.read("ppt/presProps.xml").decode("utf-8", "ignore") \
                if "ppt/presProps.xml" in names else ""
    except Exception:
        pres_props = ""
    checks = [
        {"check": "页数 >= 2", "pass": len(slides) >= 2, "detail": len(slides)},
        {"check": "每页都有图片", "pass": all(p >= 1 for p in pics), "detail": pics},
        {"check": "每页都有自动换片", "pass": all(t is not None for t in tr), "detail": adv},
        {"check": "advTm 均为正整数", "pass": all(isinstance(v, int) and v > 0 for v in adv), "detail": adv},
        {"check": "已设置放映循环（presProps.xml）",
         "pass": "<p:showPr" in pres_props and 'loop="1"' in pres_props,
         "detail": "p:presentationPr/p:showPr"},
        # 注：自动换片是否被阅读器真正执行，无法静态验证，需人工放映确认一次
    ]
    r = {"kind": "pptx", "slides": len(slides), "bytes": os.path.getsize(path),
         "results": checks, "total_ms": sum(v for v in adv if isinstance(v, int))}
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--kind", choices=("gif", "html", "pptx"), default=None)
    ap.add_argument("--duration", type=float, default=None,
                    help="GIF 校验的期望总时长（秒）；缺省只做 >=8s 兜底检查")
    a = ap.parse_args()
    kind = a.kind or {".gif": "gif", ".html": "html", ".pptx": "pptx"}.get(
        os.path.splitext(a.file)[1].lower())
    if kind is None:
        print(json.dumps({"fatal": "无法识别类型，请用 --kind 指定"}, ensure_ascii=False))
        return 2
    try:
        if kind == "gif":
            r = check_gif(a.file, a.duration)
        else:
            r = {"html": check_html, "pptx": check_pptx}[kind](a.file)
    except ImportError:
        print(json.dumps({"fatal": "缺少依赖（PIL/python-pptx）"}, ensure_ascii=False))
        return 2
    r["failed"] = sum(1 for c in r["results"] if not c["pass"])
    r["total"] = len(r["results"])
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""产线：PPTX（一页一相位 + 自动换片 + 放映循环）。

用法: python build_pptx.py <config.json> [--width 1600] [--advance-ms 2500]

诚实说明（与 SKILL.md §6 一致，勿再夸大）：
- 字幕画在图片里，幻灯片内**没有**可编辑文字；
- 每页换片时长默认取该相位在配置里的时长（--advance-ms 仅作兜底）；
- 相位间隙与首尾停顿都会生成干净底图页，保证 ΣadvTm = duration；
- 循环放映通过 ppt/presProps.xml 的 <p:presentationPr><p:showPr loop="1"/> 设置，
  个别阅读器可能忽略。
"""
import argparse
import json
import os
import sys

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overlay_frames import fit, render_frame, render_vector_base, validate_config  # noqa: E402

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def set_advance(slide, ms):
    """写入 <p:transition advTm=...>，让幻灯片自动前进。失败返回 False。"""
    try:
        from lxml import etree
        el = slide._element
        tr = el.find(f"{{{P_NS}}}transition")
        if tr is None:
            tr = etree.SubElement(el, f"{{{P_NS}}}transition")
        tr.set("advTm", str(int(ms)))
        etree.SubElement(tr, f"{{{P_NS}}}fade")
        return True
    except Exception:
        return False


def set_slideshow_loop(pptx_path):
    """把 <p:showPr loop="1"/> 写进 ppt/presProps.xml（PresentationML 规定 showPr
    的父元素是 p:presentationPr，不能挂在 presentation.xml 的 p:presentation 下）。
    必要时补 [Content_Types].xml 覆盖项与 presentation.xml.rels 关系。失败返回 False。
    """
    import re
    import zipfile
    try:
        with zipfile.ZipFile(pptx_path) as zin:
            data = {n: zin.read(n) for n in zin.namelist()}
        # 1) presProps.xml
        xml = data.get("ppt/presProps.xml")
        if xml is None:
            xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<p:presentationPr xmlns:p="http://schemas.openxmlformats.org/'
                   'presentationml/2006/main" '
                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>'
                   ).encode("utf-8")
        xml = re.sub(rb"<p:showPr[^>]*>.*?</p:showPr>|<p:showPr[^>]*/>", b"", xml,
                     flags=re.S)
        m = re.search(rb"<p:presentationPr[^>]*>", xml)
        xml = xml[:m.end()] + b'<p:showPr loop="1"/>' + xml[m.end():]
        data["ppt/presProps.xml"] = xml
        # 2) [Content_Types].xml
        ct = data["[Content_Types].xml"].decode("utf-8")
        if "presProps+xml" not in ct:
            ct = ct.replace(
                "</Types>",
                '<Override PartName="/ppt/presProps.xml" ContentType='
                '"application/vnd.openxmlformats-officedocument.presentationml.'
                'presProps+xml"/></Types>')
            data["[Content_Types].xml"] = ct.encode("utf-8")
        # 3) presentation.xml.rels
        rels = data["ppt/_rels/presentation.xml.rels"].decode("utf-8")
        if "presProps.xml" not in rels:
            ids = [int(x) for x in re.findall(r'Id="rId(\d+)"', rels)] or [0]
            rid = f"rId{max(ids) + 1}"
            rels = rels.replace(
                "</Relationships>",
                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                f'officeDocument/2006/relationships/presProps" Target="presProps.xml"/>'
                f"</Relationships>")
            data["ppt/_rels/presentation.xml.rels"] = rels.encode("utf-8")
        # 沙箱可能禁止 os.replace 覆盖已有文件：在内存里重建 ZIP 后直接写回
        import io as _io
        buf = _io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for name, blob in data.items():
                zout.writestr(name, blob)
        with open(pptx_path, "wb") as f:
            f.write(buf.getvalue())
        return True
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--advance-ms", type=int, default=2500)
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

    zones = dict(cfg.get("zones", {}))
    for k, v in cfg.get("boxes", {}).items():
        zones.setdefault(k, v)
    phases = cfg["phases"]
    tmpdir = os.path.join(os.path.dirname(cfg["out_pptx"]) or ".", "_frames")
    os.makedirs(tmpdir, exist_ok=True)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    auto = 0

    def add_slide(img):
        path = os.path.join(tmpdir, f"s{len(prs.slides._sldIdLst):03d}.png")
        img.save(path)
        slide = prs.slides.add_slide(blank)
        iw, ih = img.size
        margin = Inches(0.35)
        avail_w = prs.slide_width - 2 * margin
        avail_h = prs.slide_height - 2 * margin
        w = min(avail_w, int(avail_h * iw / ih))
        h = int(w * ih / iw)
        slide.shapes.add_picture(path, int((prs.slide_width - w) / 2),
                                 int((prs.slide_height - h) / 2), width=w, height=h)
        return slide

    T = float(cfg.get("duration", 12.0))

    def gap_slide(gap_s):
        if gap_s <= 0:
            return
        img = render_frame(base, zones, [], (31, 39, 51), "",
                           progress=0.0, scale=scale,
                           fx={"glyph": None, "note": cfg.get("note"),
                               "footer": cfg.get("footer"),
                               "style": cfg.get("style", "S1")})
        auto_add(add_slide(img), int(round(gap_s * 1000)))

    def auto_add(slide, ms):
        nonlocal auto
        auto += 1 if set_advance(slide, ms) else 0

    # 首相位之前的停顿
    prev_end = 0.0
    for ph in phases:
        s, e = float(ph["start"]), float(ph["end"])
        gap_slide(s - prev_end)  # 相位间隙也生成干净底图页，保证总时长 = duration
        frac = 0.5  # PPTX 是相位代表帧：取相位中点，扫描带/弧线/光点各就各位
        img = render_frame(base, zones, ph.get("zones", []),
                           hex_rgb(ph.get("color", "#0f8b8d")), ph.get("caption", ""),
                           progress=1.0, scale=scale,
                           fx={"sweep": (ph.get("sweep") and ph.get("zones")
                                         and ph["zones"][0]) or None,
                               "arcs": ph.get("arcs"),
                               "flow": ph.get("flow"),
                               "rows": cfg.get("rows", {}),
                               "frac": frac,
                               "glyph": ph.get("glyph"),
                               "note": cfg.get("note"),
                               "footer": cfg.get("footer"),
                               "style": cfg.get("style", "S1")})
        # 换片时长 = 该相位的时长（配置里的 end-start），--advance-ms 仅作兜底
        auto_add(add_slide(img), int(round((e - s) * 1000)) or a.advance_ms)
        prev_end = e

    last_end = prev_end

    # 结尾：结论页/收尾页补满 duration，保证总时长 = 用户所选时长
    tail_ms = int(round((T - last_end) * 1000))
    if tail_ms > 0:
        img = render_frame(base, zones, [], (31, 39, 51), "",
                           progress=1.0, scale=scale,
                           takeaway=cfg.get("takeaway") or None,
                           fx={"glyph": None, "note": cfg.get("note"),
                               "footer": cfg.get("footer"),
                               "style": cfg.get("style", "S1")})
        auto_add(add_slide(img), tail_ms)

    out = cfg["out_pptx"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    prs.save(out)
    looped = set_slideshow_loop(out)
    import shutil
    shutil.rmtree(tmpdir, ignore_errors=True)  # 清理帧缓存目录
    print(json.dumps({"out": out, "slides": len(prs.slides._sldIdLst),
                      "auto_advance": auto, "loop": looped,
                      "bytes": os.path.getsize(out)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""把一篇 PDF 的全部配图取出来存进图库（供后续反复做动图，无需再次上传）。

用法:
    python extract_figures.py <paper.pdf> [--out figures] [--dpi 400]
                              [--force] [--figure N] [--title ...] [--doi ...]

产出:
    <out>/<slug>/fig01.png … figNN.png（同号重复自动加 _2/_3 数字后缀）
    <out>/<slug>/manifest.json

依赖: pypdfium2, Pillow, numpy（托管 Python Cell 已具备）。
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

import numpy as np
import pypdfium2 as pdfium
from PIL import Image

# 题注模式：英文 Figure/Fig. 与中文"图"，编号允许字母后缀（Figure A1、图 S1）；
# 编号后可接 . 空格 : ： , ) 等分隔
CAP_RE = re.compile(r"(Figure|Fig\.|图)\s*([A-Za-z]?\d+)[\.\s,:：\)]")
PAD_PT = 6.0
GAP_PT = 30.0           # 图与上方正文之间的断开阈值（pt）
MIN_H_PT = 30.0         # 低于此高度视为定位可疑
CAP_MAX_CHARS = 600     # 题注所在段落的长度上限；超长段落按正文处理
BODY_VERBS = ("shows", "showed", "demonstrates", "illustrates",
              "presents", "describes", "depicts", "reports", "summarizes")


def find_captions(page):
    """找题注。返回 [(num, caption_text, (l, top, r, bottom))]，坐标 top-origin。

    注意：count_rects()/get_rect() 给的是"行段"而不是字符，不能与字符索引配对；
    定位一律用 get_charbox(char_index)。
    过滤规则：
    1) 必须行首（前一字符是换行）；
    2) 题注取到所在段落末尾（空行/超 600 字符截断）——多行题注不会丢后半段；
    3) 段落超长、或编号后紧跟 shows/describes 等叙述动词 → 按正文引用处理。
    """
    tp = page.get_textpage()
    text = tp.get_text_range()
    H = page.get_size()[1]
    n = tp.count_chars()
    out = []
    for m in CAP_RE.finditer(text):
        s = m.start()
        if s != 0 and text[s - 1] != "\n":
            continue  # 非行首：是正文引用，不是题注
        # 找段落末尾：第一个空行（\n\n 或 \r\n\r\n），同时兼容纯 \n 文本
        para_end = len(text)
        for mm in re.finditer(r"\r?\n\s*\r?\n", text[s:]):
            para_end = s + mm.start()
            break
        cap = text[s:min(para_end, s + CAP_MAX_CHARS)].strip()
        if not cap or len(cap) >= CAP_MAX_CHARS:
            continue  # 段落超长，这是正文叙述
        after = text[m.end():m.end() + 20].lstrip(" .:：\t")
        if after.lower().startswith(BODY_VERBS):
            continue  # "Figure 1 shows/describes …" 是正文引用
        boxes = [tp.get_charbox(k) for k in range(s, min(s + len(cap), n))]
        if not boxes:
            continue
        l = min(b[0] for b in boxes)
        b_ = min(b[1] for b in boxes)
        r = max(b[2] for b in boxes)
        t = max(b[3] for b in boxes)
        out.append((m.group(2), cap, (l, H - t, r, H - b_)))
    return out


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def slugify(name, limit=40):
    # 保留 Unicode 词字符（含 CJK）：中文标题不再全部坍缩成 "paper"
    s = re.sub(r"[^\w]+", "-", name.lower(), flags=re.UNICODE).strip("-")
    return (s[:limit].rstrip("-") or "paper")


def ink_bbox(dark, scale, x0, x1, y_from, y_to):
    """在给定像素带里找暗像素包围盒，返回 pt 坐标 (l, top, r, bottom)。None = 无墨。"""
    h, w = dark.shape
    px0 = max(0, int(x0 * scale))
    px1 = min(w, int(x1 * scale))
    py0 = max(0, int(y_from * scale))
    py1 = min(h, int(y_to * scale))
    if px1 <= px0 or py1 <= py0:
        return None
    sub = dark[py0:py1, px0:px1]
    ys, xs = np.where(sub)
    if len(xs) == 0:
        return None
    return ((px0 + xs.min()) / scale, (py0 + ys.min()) / scale,
            (px0 + xs.max()) / scale, (py0 + ys.max()) / scale)


def trim_top(dark, scale, x0, x1, top_limit, bottom_pt, gap=GAP_PT):
    """从题注往上走，遇到大于 gap 的空白行就停（把上方正文切掉）。"""
    h, w = dark.shape
    px0, px1 = max(0, int(x0 * scale)), min(w, int(x1 * scale))
    py0, py1 = int(top_limit * scale), int(bottom_pt * scale)
    if py1 <= py0:
        return bottom_pt
    rows = dark[py0:py1, px0:px1].sum(axis=1)
    blank = rows < max(1, (px1 - px0) * 0.004)
    run, cut = 0, py0
    for i in range(len(blank) - 1, -1, -1):
        if blank[i]:
            run += 1
        else:
            if run * 1.0 / scale > gap:
                cut = py0 + i + 1
                break
            run = 0
    return max(top_limit, cut / scale)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out", default="figures")
    ap.add_argument("--dpi", type=int, default=400)
    ap.add_argument("--probe-dpi", type=int, default=150)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--figure", default=None, help="只重建指定编号的图（如 3 或 A1）")
    ap.add_argument("--page", type=int, default=None, help="人工兜底用：图所在页码")
    ap.add_argument("--bbox", default=None,
                    help="人工兜底用：'l,t,r,b'（pt，页顶原点），配合 --figure/--page")
    ap.add_argument("--title", default=None)
    ap.add_argument("--doi", default=None)
    args = ap.parse_args()

    pdf_path = args.pdf
    if not os.path.isfile(pdf_path):
        print(json.dumps({"error": f"文件不存在: {pdf_path}"}, ensure_ascii=False))
        return 2

    digest = sha256(pdf_path)
    title = args.title or os.path.splitext(os.path.basename(pdf_path))[0]
    slug = slugify(title)
    outdir = os.path.join(args.out, slug)
    manifest_path = os.path.join(outdir, "manifest.json")

    if os.path.isfile(manifest_path) and not args.force:
        try:
            old = json.load(open(manifest_path, encoding="utf-8"))
        except Exception:
            old = None
        if old and old.get("paper", {}).get("pdf_sha256") == digest:
            if not args.figure:
                n = len(old.get("figures", []))
                print(json.dumps({"reused": outdir, "figures": n,
                                  "message": "同一份 PDF，直接复用图库"}, ensure_ascii=False))
                return 0
            print(json.dumps({"note": "--figure 单图重建，忽略目录复用"}, ensure_ascii=False))
        if not args.figure:
            # 与文档一致：PDF 变了必须先问用户，绝不静默重建
            print(json.dumps({"blocked": outdir,
                              "message": "检测到 PDF 与图库的 sha256 不一致。"
                                         "确认要重建请加 --force（或 --figure N 只重建一张）。"},
                             ensure_ascii=False))
            return 3
        print(json.dumps({"note": "--figure 指定的单图重建，忽略目录 sha 差异"}, ensure_ascii=False))

    os.makedirs(outdir, exist_ok=True)
    doc = pdfium.PdfDocument(pdf_path)
    n_pages = len(doc)  # 该版本 pypdfium2 无 page_count 属性
    render_scale = args.dpi / 72.0
    probe_scale = args.probe_dpi / 72.0

    figures, used_names = [], {}

    # ---- 人工兜底：--figure N --page P --bbox l,t,r,b 直接按手工坐标裁 ----
    if args.figure and args.bbox and args.page:
        try:
            l, t, r, b = [float(v) for v in args.bbox.split(",")]
        except ValueError:
            print(json.dumps({"fatal": "--bbox 需要 4 个逗号分隔的数字: l,t,r,b"}, ensure_ascii=False))
            return 2
        if not (1 <= args.page <= len(doc)):
            print(json.dumps({"fatal": f"--page {args.page} 超出范围（1–{len(doc)}）"},
                             ensure_ascii=False))
            return 2
        page = doc[args.page - 1]
        W, H = page.get_size()
        # 边界检查：夹紧到页面范围内，且必须构成非空矩形
        l = min(max(l, 0.0), W)
        r = min(max(r, 0.0), W)
        t = min(max(t, 0.0), H)
        b = min(max(b, 0.0), H)
        if r - l < 1 or b - t < 1:
            print(json.dumps({"fatal": f"--bbox 不是一个有效矩形: {l},{t},{r},{b}"},
                             ensure_ascii=False))
            return 2
        full = page.render(scale=render_scale).to_pil()
        crop = full.crop((int(l * render_scale), int(t * render_scale),
                          int(r * render_scale), int(b * render_scale)))
        base = f"fig{args.figure}"
        name = f"{base}.png"
        path = os.path.join(outdir, name)
        crop.save(path)
        figures.append({
            "id": args.figure, "label": f"Figure {args.figure}", "caption": "(manual bbox)",
            "page": args.page, "bbox_pt": [l, t, r, b], "png": name,
            "size_px": list(crop.size), "bytes": os.path.getsize(path),
            "sha256": sha256(path), "status": "ok", "column": "manual",
            "rebuilt_from_sha256": digest,
        })
        print(json.dumps({"out": path, "figure": args.figure, "page": args.page,
                          "size": crop.size, "status": "ok(manual)"}, ensure_ascii=False))
        manifest = {
            "paper": {"title": title, "doi": args.doi, "pdf_sha256": digest,
                      "pages": n_pages, "extractor": "extract_figures.py v2",
                      "extracted_at": datetime.datetime.now(datetime.timezone.utc)
                                      .strftime("%Y-%m-%dT%H:%M:%SZ")},
            "dpi": args.dpi,
            "figures": figures,
        }
        _merge_and_write_manifest(manifest_path, manifest, args, figures, digest)
        return 0

    page_cache = {}  # 400dpi 整页渲染按页缓存，同页多图不重复渲染
    for pno in range(n_pages):
        page = doc[pno]
        W, H = page.get_size()
        caps = find_captions(page)
        if not caps:
            continue
        probe = page.render(scale=probe_scale).to_pil()
        dark = (np.asarray(probe.convert("L")) < 160)

        for num, cap_text, (cl, ctop, cr, cbot) in caps:
            if args.figure and str(num) != str(args.figure):
                continue
            # 通栏判定：题注横跨全页，或**栏间沟槽有墨**（正文双栏之间是空白，
            # 通栏图必然跨过中线；比"全页墨迹宽度>75%"可靠，不会被双栏正文骗到）。
            col_mid = (cl + cr) / 2
            x0, x1 = (0.0, W / 2) if col_mid < W / 2 else (W / 2, W)
            col = "L" if col_mid < W / 2 else "R"
            y_top_probe = trim_top(dark, probe_scale, x0, x1, 0.0, ctop - 2)
            gutter = ink_bbox(dark, probe_scale, W / 2 - 4, W / 2 + 4,
                              y_top_probe, ctop - 2)
            cap_spans = (cr - cl) > 0.55 * W
            if cap_spans or gutter:
                x0, x1, col = 0.0, W, "full"
            y_top_limit = trim_top(dark, probe_scale, x0, x1, 0.0, ctop - 2)
            bb = ink_bbox(dark, probe_scale, x0, x1, y_top_limit, ctop - 2)
            if not bb:
                figures.append({"id": num, "label": f"Figure {num}", "caption": cap_text,
                                "page": pno + 1, "bbox_pt": None, "png": None,
                                "status": "failed"})
                continue
            l = max(0.0, bb[0] - PAD_PT)
            r = min(W, bb[2] + PAD_PT)
            t = max(0.0, bb[1] - PAD_PT)
            b = min(H, cbot + PAD_PT)          # 含原图题注（多行题注已含末行）
            status = "ok" if (b - t) >= MIN_H_PT else "small"
            # 跨栏检测：单栏裁切却越过中线 → 标记人工复核
            if col == "L" and bb[2] > W / 2 + PAD_PT:
                status = "review"
            if col == "R" and bb[0] < W / 2 - PAD_PT:
                status = "review"

            full = page_cache.get(pno)
            if full is None:
                full = page.render(scale=render_scale).to_pil()
                page_cache[pno] = full
            crop = full.crop((int(l * render_scale), int(t * render_scale),
                              int(r * render_scale), int(b * render_scale)))
            base = f"fig{num}"
            used_names[base] = used_names.get(base, 0) + 1
            cnt = used_names[base]
            # 数字后缀：fig3 / fig3_2 / fig3_3 …（字母后缀 27 次会溢出）
            name = f"{base}.png" if cnt == 1 else f"{base}_{cnt}.png"
            path = os.path.join(outdir, name)
            crop.save(path)
            figures.append({
                "id": num, "label": f"Figure {num}", "caption": cap_text, "page": pno + 1,
                "bbox_pt": [round(v, 1) for v in (l, t, r, b)],
                "png": name, "size_px": list(crop.size), "bytes": os.path.getsize(path),
                "sha256": sha256(path), "status": status, "column": col,
            })
            print(f"  p{pno+1} Figure {num}: {name} {crop.size} [{status}] {cap_text[:50]}")

    manifest = {
        "paper": {"title": title, "doi": args.doi, "pdf_sha256": digest,
                  "pages": n_pages,
                  "extracted_at": datetime.datetime.now(datetime.timezone.utc)
                                  .strftime("%Y-%m-%dT%H:%M:%SZ"),
                  "extractor": "extract_figures.py v2"},
        "dpi": args.dpi,
        "figures": figures,
    }
    _merge_and_write_manifest(manifest_path, manifest, args, figures, digest)
    bad = [f["label"] for f in figures if f["status"] != "ok"]
    print(json.dumps({"outdir": outdir, "figures": len(figures), "needs_review": bad},
                     ensure_ascii=False))
    return 0


def _merge_and_write_manifest(manifest_path, manifest, args, figures, digest):
    """写 manifest；--figure 单图重建时与旧记录合并，且不冒充全库版本。"""
    if args.figure:
        # 单图重建：不更新 paper.pdf_sha256（其余图仍来自旧 PDF，不能冒充同一版本），
        # 只把重建来源记到图级别与备注里。旧 manifest 损坏时报出来，不静默丢弃。
        try:
            old = json.load(open(manifest_path, encoding="utf-8"))
            manifest["paper"] = old.get("paper", manifest["paper"])
            manifest["paper"]["note"] = (f"图 {args.figure} 曾单独重建"
                                         f"（sha256={digest[:12]}…），其余图仍来自原版本")
            # 合并键：failed 图的 png=None，多张会互相挤掉，用 id+page 兜底
            def _key(f):
                return f.get("png") or f"failed:{f.get('id')}:{f.get('page')}"
            keep = {_key(f): f for f in old.get("figures", [])}
            for f in figures:
                f.setdefault("rebuilt_from_sha256", digest)
                keep[_key(f)] = f
            manifest["figures"] = sorted(keep.values(), key=lambda f: str(f["id"]))
        except FileNotFoundError:
            pass  # 首次建库，无旧记录可合并
        except Exception as e:
            print(json.dumps({"error": f"旧 manifest 无法读取，跳过合并: {e}"},
                             ensure_ascii=False))
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    sys.exit(main())

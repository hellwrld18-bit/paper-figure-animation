# -*- coding: utf-8 -*-
"""包内回归测试：不依赖任何外部论文，复现"四种形态 + 两个自检器"的核心路径。

用法:
    python scripts/selftest.py [--outdir output]

流程：
  1. 合成一张 400×300 的假底图（不需要 PDF）；
  2. overlay 示例跑 SVG / HTML / GIF / PPTX 四个生成器；
  3. redraw 示例（矢量底图）跑 SVG / GIF / PPTX；
  4. 全部产物跑 validate_svg.py 或 validate_pipelines.py。
退出码 0 = 全部通过。
"""
import argparse
import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))  # 允许从包外调用

import overlay_frames  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def run(script, argv):
    sys.argv = [script] + argv
    runpy.run_path(os.path.join(HERE, script), run_name="__main__")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="output")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)

    # 0) 编译检查：所有脚本必须能通过编译（SyntaxError 只有跑时才炸，必须先拦）
    import py_compile
    ok = True
    for fname in sorted(os.listdir(HERE)):
        if fname.endswith(".py"):
            try:
                py_compile.compile(os.path.join(HERE, fname), doraise=True)
                print(f"编译检查 {fname:32s} OK")
            except Exception as e:
                print(f"编译检查 {fname:32s} FAIL {e}")
                ok = False

    # 1) 合成底图
    base_png = os.path.join(a.outdir, "selftest_base.png")
    im = Image.new("RGB", (400, 300), "#ffffff")
    d = ImageDraw.Draw(im)
    d.rectangle([20, 40, 120, 140], outline="#3a4453", width=2)
    d.rectangle([200, 40, 300, 140], outline="#3a4453", width=2)
    d.rectangle([100, 180, 320, 260], outline="#3a4453", width=2)
    im.save(base_png)

    overlay_cfg = {
        "title": "selftest overlay",
        "base_png": base_png, "duration": 12.0,
        "zones": {"a": [10, 30, 130, 150], "b": [190, 30, 310, 150], "c": [90, 170, 330, 270]},
        "rows": {"r1": 90},
        "phases": [
            {"start": 0.5, "end": 2.2, "zones": ["a"], "color": "#0f8b8d",
             "caption": "① 第一相", "sweep": True,
             "flow": {"row": "r1", "dir": "lr"}},
            {"start": 2.2, "end": 4.4, "zones": ["b"], "color": "#6b4fbb",
             "caption": "② 第二相",
             "arcs": [{"from": [130, 90], "to": [200, 90], "bend": -0.4}]},
            {"start": 4.4, "end": 5.6, "zones": ["c"], "color": "#b8860b",
             "caption": "③ 第三相"}],
        "takeaway": "selftest：叠加产线。",
    }
    redraw_cfg = {
        "title": "selftest redraw",
        "canvas": {"w": 640, "h": 300}, "style": "S1",
        "boxes": {"x": [30, 60, 180, 160], "y": [240, 60, 360, 160], "z": [400, 60, 520, 160]},
        "labels": {"x": "X", "y": "Y", "z": "Z"},
        "duration": 12.0, "rows": {"r1": 110},
        "phases": [
            {"start": 0.5, "end": 2.0, "zones": ["x"], "color": "#0f8b8d",
             "sweep": True, "caption": "① 重绘第一相"},
            {"start": 2.0, "end": 3.8, "zones": ["y"], "color": "#6b4fbb",
             "caption": "② 重绘第二相",
             "arcs": [{"from": [180, 110], "to": [240, 110], "bend": -0.4}]},
            {"start": 3.8, "end": 5.5, "zones": ["z"], "color": "#2f7d4f",
             "caption": "③ 重绘第三相", "flow": {"row": "r1", "dir": "lr"}}],
        "takeaway": "selftest：重绘产线。",
    }

    products = []
    for name, cfg, gen, out_key, extra in (
        ("overlay", overlay_cfg, "build_overlay_svg.py", "out_svg", []),
        ("overlay", overlay_cfg, "build_html_player.py", "out_html", []),
        ("overlay", overlay_cfg, "build_gif.py", "out_gif",
         ["--fps", "6", "--width", "600"]),
        ("overlay", overlay_cfg, "build_pptx.py", "out_pptx", ["--width", "1200"]),
        ("redraw", redraw_cfg, "build_overlay_svg.py", "out_svg", []),
        ("redraw", redraw_cfg, "build_html_player.py", "out_html", []),
        ("redraw", redraw_cfg, "build_gif.py", "out_gif",
         ["--fps", "6", "--width", "600"]),
        ("redraw", redraw_cfg, "build_pptx.py", "out_pptx", ["--width", "1200"]),
        # 负例 1：带 2.6s 相位间隙的配置 → PPTX 总时长仍须等于 duration
        ("gaps", dict(overlay_cfg, duration=12.0, phases=[
            {"start": 0.5, "end": 2.0, "zones": ["a"], "color": "#0f8b8d",
             "caption": "① 间隙测试"},
            {"start": 4.6, "end": 7.0, "zones": ["b"], "color": "#6b4fbb",
             "caption": "② 间隙测试"}]),
         "build_pptx.py", "out_pptx", ["--width", "1200"]),
        # 负例 2：arcs 从 0 秒开始 → SVG 的 keyTimes 仍须合法
        ("arc0", dict(overlay_cfg, phases=[
            {"start": 0.0, "end": 3.0, "zones": ["a"], "color": "#0f8b8d",
             "caption": "① 零点弧线", "arcs": [{"from": [130, 90], "to": [200, 90]}]},
            {"start": 3.0, "end": 5.6, "zones": ["c"], "color": "#b8860b",
             "caption": "② 收尾"}]),
         "build_overlay_svg.py", "out_svg", []),
    ):
        ext = {"out_svg": "svg", "out_html": "html", "out_gif": "gif", "out_pptx": "pptx"}[out_key]
        cfg = dict(cfg)
        cfg[out_key] = os.path.join(a.outdir, f"selftest_{name}_{ext}.{ext}")
        cfg_path = os.path.join(a.outdir, f"selftest_{name}.config.json")
        json.dump(cfg, open(cfg_path, "w", encoding="utf-8"), ensure_ascii=False)
        run(gen, [cfg_path] + extra)
        products.append((name, ext, cfg[out_key]))

    # 2) 全部产物过自检器
    import io, contextlib
    nv = {"__name__": "v"}
    exec(compile(open(os.path.join(HERE, "validate_svg.py"), encoding="utf-8").read(),
                 "v.py", "exec"), nv)
    np_ = {"__name__": "p"}
    exec(compile(open(os.path.join(HERE, "validate_pipelines.py"), encoding="utf-8").read(),
                 "p.py", "exec"), np_)

    ok = True
    print("\n=== selftest ===")
    for name, ext, path in products:
        mod, args = (nv, [path, "--img-height", "300"]) if ext == "svg" else (
            np_, [path, "--kind", {"html": "html", "gif": "gif", "pptx": "pptx"}[ext]])
        sys.argv = ["x"] + args
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                mod["main"]()
            r = json.loads(buf.getvalue())
        except SystemExit as e:
            r = {"fatal": f"exit {e.code}"}
        bad = [c["check"] for c in r.get("results", []) if not c["pass"]]
        print(f"{os.path.basename(path):40s} failed={r.get('failed', '?')}/{r.get('total', '?')} {bad}")
        ok = ok and r.get("failed") == 0

    # 3) 语义断言：结构校验发现不了的错误（上一轮审计的教训）
    from PIL import Image as _Img
    import json as _json
    for name, ext, path in products:
        if ext == "pptx":
            # PPTX 总时长必须等于 duration（±0.5s）
            from pptx import Presentation as _P
            P_NS = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
            prs = _P(path)
            total = sum(int(sl._element.find(f"{P_NS}transition").get("advTm"))
                        for sl in prs.slides)
            passed = abs(total - 12000) <= 500
            print(f"{os.path.basename(path):40s} total_ms={total} (期望 12000) {'OK' if passed else 'FAIL'}")
            ok = ok and passed
        if ext == "html":
            # HTML 必须包含动画原语与结论分支，且光点数量与 SVG/GIF 一致（默认 3）
            h = open(path, encoding="utf-8").read()
            passed = ('class="ring arc"' in h and 'class="ring sweep"' in h
                      and 'class="ring flowdot"' in h
                      and "takeaway" in h and "atEnd" in h
                      and h.count('class="ring flowdot"') == 3)
            print(f"{os.path.basename(path):40s} 原语+结论分支 {'OK' if passed else 'FAIL'}")
            ok = ok and passed
        if ext == "gif" and name == "redraw":
            # 带扫描带/弧线的 GIF 必然产生更多唯一帧（相位静止会被去重成 ~5 帧）
            n = _Img.open(path).n_frames
            passed = n >= 10
            print(f"{os.path.basename(path):40s} 动画帧数 {n} >= 10 {'OK' if passed else 'FAIL'}")
            ok = ok and passed

    # 4) 负例：validate_config 必须拒绝坏配置
    import importlib
    of = importlib.import_module("overlay_frames")
    for label, bad_cfg in (
        ("未知 zone", {"phases": [{"start": 0, "end": 2, "zones": ["nope"],
                                   "caption": "x"}]}),
        ("end 超出 duration", {"duration": 5, "phases": [
            {"start": 0, "end": 8, "zones": ["a"], "caption": "x"}]}),
        ("end <= start", {"phases": [{"start": 3, "end": 3, "zones": ["a"],
                                       "caption": "x"}]}),
        ("未知字段", {"phases": [{"start": 0, "end": 2, "zones": ["a"],
                                  "caption": "x", "sweeep": True}]}),
    ):
        errs = of.validate_config(bad_cfg)
        passed = len(errs) > 0
        print(f"validate_config 负例 [{label}]          {'OK' if passed else 'FAIL'}")
        ok = ok and passed
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

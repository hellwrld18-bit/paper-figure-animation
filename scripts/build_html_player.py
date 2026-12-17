# -*- coding: utf-8 -*-
"""产线：交互式 HTML（播放/暂停/单步/倍速），单文件自包含。

用法: python build_html_player.py <config.json> [--width 1400]

与 SVG 产线的区别：允许写少量脚本，因此能"停在任意相位"讲解。
图片仍以 base64 内嵌，交付单一 .html 文件。
"""
import argparse
import base64
import json
import os
import sys

from PIL import Image

TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{title}</title>
<style>
  :root {{ --ink:#1f2733; --muted:#6b7785; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:#f6f8fb; color:var(--ink);
         font-family:"Microsoft YaHei","Noto Sans SC",Helvetica,sans-serif; }}
  .wrap {{ max-width:{wrapw}px; margin:24px auto 40px; padding:0 16px; }}
  .stage {{ position:relative; background:#fff; border-radius:10px; overflow:hidden;
            box-shadow:0 2px 14px rgba(20,30,50,.10); }}
  .stage img {{ display:block; width:100%; height:auto; }}
  .stage svg {{ position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }}
  .ring {{ opacity:0; transition:opacity .18s linear; }}
  .ring.on {{ opacity:1; }}
  .cap {{ margin-top:14px; min-height:34px; font-size:19px; font-weight:700;
          text-align:center; letter-spacing:.2px; }}
  .ctl {{ margin-top:14px; display:flex; gap:10px; align-items:center; justify-content:center;
          flex-wrap:wrap; }}
  button {{ font:inherit; font-size:15px; padding:7px 16px; border-radius:8px; cursor:pointer;
            border:1px solid #cfd8e3; background:#fff; color:var(--ink); }}
  button:hover {{ border-color:#0f8b8d; color:#0f8b8d; }}
  .hint {{ margin-top:12px; text-align:center; font-size:13px; color:var(--muted); }}
</style></head>
<body><div class="wrap">
  <div class="stage">
    <img alt="{title}" src="data:image/png;base64,{b64}">
    <svg viewBox="0 0 {w} {h}" preserveAspectRatio="none">{rings}</svg>
  </div>
  <div class="cap" id="cap"><span id="glyph"></span><span id="captext"></span></div>
  <div class="cap" id="note" style="font-size:14px;font-weight:400;color:#6b7785;min-height:0">{note}</div>
  <div class="ctl">
    <button id="play">⏸ 暂停</button>
    <button id="prev">◀ 上一相位</button>
    <button id="next">下一相位 ▶</button>
    <button id="speed">速度 1.0×</button>
    <button id="reset">↺ 重播</button>
  </div>
  <div class="hint">空格 播放/暂停 · ← → 切换相位 · 每个相位可停下来讲解</div>
  <div class="hint" style="text-align:right">{footer}</div>
</div>
<script>
const PHASES = {phases};
const T = {dur};
let t = 0, playing = true, rate = 1.0, last = performance.now();
const $ = id => document.getElementById(id);
const groups = () => Array.from(document.querySelectorAll('g[data-ph]'));

function phaseIndex(time) {{
  for (let i = 0; i < PHASES.length; i++) {{
    if (time >= PHASES[i].start && time < PHASES[i].end) return i;
  }}
  // 首相位之前与相位间隙：返回 -1 = 干净底图，绝不回退到最后一相位
  return -1;
}}

function render() {{
  const i = phaseIndex(t);
  const atEnd = t >= PHASES[PHASES.length - 1].end;
  groups().forEach((g, k) => {{
    g.querySelectorAll('.ring').forEach(r => r.classList.toggle('on', k === i));
  }});
  if (i < 0 && !atEnd) {{
    $('captext').textContent = '';
    $('glyph').textContent = '';
    $('cap').style.color = '';
  }} else {{
    // 结尾显示结论，其余显示当前相位字幕（结论只属于 atEnd 段）
    $('captext').textContent = atEnd ? PHASES[PHASES.length - 1].takeaway : PHASES[i].caption;
    $('glyph').textContent = atEnd ? '' : (PHASES[i].glyph || '');
    $('cap').style.color = atEnd ? '' : PHASES[i].color;
  }}
  // ---- 动画原语：按相位内进度驱动（与 SVG/GIF 同一套时间语义）----
  const ph = i < 0 ? null : PHASES[i];
  const frac = ph ? Math.min(1, Math.max(0, (t - ph.start) / (ph.end - ph.start))) : 0;
  groups().forEach((g, k) => {{
    if (k !== i) return;
    g.querySelectorAll('.sweep').forEach(el => {{
      const x0 = +el.dataset.x0, x1 = +el.dataset.x1, bw = +el.dataset.bw;
      el.setAttribute('x', Math.min(x1 - 2, x0 - bw + frac * (x1 - x0 + bw)));
    }});
    g.querySelectorAll('.arc').forEach(el => {{
      const len = +el.dataset.len;
      el.style.strokeDasharray = len;
      el.style.strokeDashoffset = len * (1 - Math.min(1, frac / 0.5));
    }});
    g.querySelectorAll('.flowdot').forEach((el, j) => {{
      const f = Math.min(1, Math.max(0, (frac - 0.25 * j) / 0.75));
      el.setAttribute('cx', +el.dataset.xa + f * (+el.dataset.xb - +el.dataset.xa));
    }});
  }});
}}

function loop(now) {{
  const dt = (now - last) / 1000; last = now;
  if (playing) {{
    t += dt * rate;
    if (t >= T) t = 0;          // 循环
    render();
  }}
  requestAnimationFrame(loop);
}}

function seekToPhase(delta) {{
  // 结尾结论页时 phaseIndex=-1，"上一相位"应回到最后一相而不是第 0 相
  const cur = phaseIndex(t);
  const base = (cur < 0 && t >= PHASES[PHASES.length - 1].end)
    ? PHASES.length - 1 : cur;
  const i = Math.max(0, Math.min(PHASES.length - 1, base + delta));
  t = PHASES[i].start + 0.01;
  render();
}}

$('play').onclick = () => {{
  playing = !playing; last = performance.now();
  $('play').textContent = playing ? '⏸ 暂停' : '▶ 播放';
}};
$('prev').onclick = () => {{ playing = false; $('play').textContent = '▶ 播放'; seekToPhase(-1); }};
$('next').onclick = () => {{ playing = false; $('play').textContent = '▶ 播放'; seekToPhase(1); }};
$('speed').onclick = () => {{
  rate = rate === 1 ? 0.5 : (rate === 0.5 ? 2 : 1);
  $('speed').textContent = '速度 ' + rate.toFixed(1) + '×';
}};
$('reset').onclick = () => {{ t = 0; playing = true; $('play').textContent = '⏸ 暂停'; render(); }};
document.addEventListener('keydown', e => {{
  if (e.code === 'Space') {{ e.preventDefault(); $('play').click(); }}
  if (e.code === 'ArrowLeft') $('prev').click();
  if (e.code === 'ArrowRight') $('next').click();
}});
render(); requestAnimationFrame(loop);
</script>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--width", type=int, default=1400)
    a = ap.parse_args()

    cfg = json.load(open(a.config, encoding="utf-8"))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from overlay_frames import fit, render_vector_base, validate_config
    errs = validate_config(cfg)
    if errs:
        print(json.dumps({"fatal": "配置校验失败", "errors": errs}, ensure_ascii=False, indent=2))
        return 2

    if cfg.get("base_png"):
        with open(cfg["base_png"], "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        W, H = Image.open(cfg["base_png"]).size
        if cfg.get("image_height"):
            H = int(cfg["image_height"])
    else:
        from PIL import Image as _I
        im = render_vector_base(cfg)
        import io as _io
        buf = _io.BytesIO()
        im.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        W, H = im.size
    zones = dict(cfg.get("zones", {}))
    for k, v in cfg.get("boxes", {}).items():
        zones.setdefault(k, v)

    rings, js = [], []

    def _q_len(x1, y1, cx, cy, x2, y2, n=24):
        pts = []
        for i in range(n + 1):
            t = i / n
            pts.append(((1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2,
                        (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2))
        return sum(((pts[i][0] - pts[i + 1][0]) ** 2
                    + (pts[i][1] - pts[i + 1][1]) ** 2) ** 0.5 for i in range(n))

    for i, ph in enumerate(cfg["phases"]):
        color = ph.get("color", "#0f8b8d")
        parts = [f'<g data-ph="{i}">']
        for z in ph["zones"]:
            x0, y0, x1, y1 = zones[z]
            parts.append(f'<rect class="ring" x="{x0}" y="{y0}" width="{x1-x0}" '
                         f'height="{y1-y0}" rx="10" fill="{color}" fill-opacity="0.10"/>')
            parts.append(f'<rect class="ring" x="{x0}" y="{y0}" width="{x1-x0}" '
                         f'height="{y1-y0}" rx="10" fill="none" stroke="{color}" stroke-width="4"/>')
        # ---- 动画原语：扫描带 / 弧线 / 光点，与 SVG/GIF 同一套时间语义 ----
        if ph.get("sweep") and ph.get("zones"):
            x0, y0, x1, y1 = zones[ph["zones"][0]]
            bw = 70
            parts.append(f'<rect class="ring sweep" x="{x0}" y="{y0}" width="{bw}" '
                         f'height="{y1-y0}" rx="6" fill="{color}" fill-opacity="0.15" '
                         f'data-x0="{x0}" data-x1="{min(x1, W - bw)}" data-bw="{bw}"/>')
        for arc in ph.get("arcs", []):
            ax1, ay1 = arc["from"]
            ax2, ay2 = arc["to"]
            bend = float(arc.get("bend", 0.3))
            cx = (ax1 + ax2) / 2 - (ay2 - ay1) * bend
            cy = (ay1 + ay2) / 2 + (ax2 - ax1) * bend
            L = _q_len(ax1, ay1, cx, cy, ax2, ay2)
            parts.append(f'<path class="ring arc" d="M {ax1} {ay1} Q {cx:.0f} {cy:.0f} '
                         f'{ax2} {ay2}" fill="none" stroke="{arc.get("color", color)}" '
                         f'stroke-width="{arc.get("width", 2.2)}" stroke-linecap="round" '
                         f'data-len="{L:.0f}"/>')
        flow = ph.get("flow")
        if flow:
            row = cfg.get("rows", {}).get(flow.get("row"))
            if row is not None:
                xa, xb = ((W * 0.82, W * 0.12) if flow.get("dir") == "rl"
                          else (W * 0.12, W * 0.82))
                # 与 SVG/GIF 一致：默认 3 个光点，按 0.25 相位滞差排队
                for j in range(int(flow.get("count", 3))):
                    parts.append(f'<circle class="ring flowdot" data-j="{j}" cy="{row}" '
                                 f'r="9" fill="{color}" data-xa="{xa:.0f}" data-xb="{xb:.0f}"/>')
        parts.append("</g>")
        rings.append("".join(parts))
        js.append({"start": ph["start"], "end": ph["end"], "color": color,
                   "caption": ph.get("caption", ""), "glyph": ph.get("glyph", ""),
                   "takeaway": cfg.get("takeaway", "")})

    # 防注入：标题/备注/脚注做 HTML 转义（含引号，防止截断 alt 属性）；
    # PHASES JSON 里的 "</" 会提前闭合 <script>，必须转义
    def h(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    phases_json = json.dumps(js, ensure_ascii=False).replace("</", "<\\/")
    note_txt = h(cfg.get("note", ""))
    footer_txt = h(cfg.get("footer", ""))
    html = TEMPLATE.format(
        title=h(cfg.get("title", "论文配图动画")),
        b64=b64, w=W, h=H, wrapw=a.width,
        rings="".join(rings),
        phases=phases_json,
        note=note_txt, footer=footer_txt,
        dur=float(cfg.get("duration", 12.0)),
    )
    out = cfg["out_html"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(json.dumps({"out": out, "bytes": os.path.getsize(out),
                      "phases": len(cfg["phases"]), "zones": len(zones)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

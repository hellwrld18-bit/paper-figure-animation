# paper-figure-animation

将学术论文中的某一张指定配图转化为循环动画，帮助读者更快理解图中的机制、时序或因果关系。支持 **SVG / HTML / GIF / PPTX** 四种输出形态与 **原图叠加 / 矢量重绘** 两种底图策略，所有产线共用同一份 JSON 配置骨架。

## 目录结构

```text
paper-figure-animation/
├── SKILL.md                      # 技能主规范与工作流定义
├── README.md                     # 使用说明（本文件）
├── references/
│   ├── figure-cache.md           # 论文图库结构、取图算法与复用规则
│   ├── output-formats.md         # 各输出形态的路线、限制与降级策略
│   ├── speed-recipes.md          # 提速实践与相位模板
│   ├── style-presets.md          # 重绘产线 S1–S4 风格预设
│   ├── suitability.md            # 配图适配性判定口径
│   └── toolchain-gotchas.md      # 工具链实测结论与已知坑
└── scripts/
    ├── extract_figures.py        # 整篇 PDF 批量取图并生成 manifest.json
    ├── overlay_frames.py         # 共享核心：风格预设、配置校验、矢量底图、帧渲染
    ├── build_overlay_svg.py      # 生成纯动画 SVG（SMIL，无脚本）
    ├── build_html_player.py      # 生成交互式 HTML 播放器
    ├── build_gif.py              # 生成 GIF（逐帧 PIL 绘制）
    ├── build_pptx.py             # 生成分步 PPTX（一页一相位 + 自动换片 + 循环）
    ├── validate_svg.py           # SVG 产物自检器
    ├── validate_pipelines.py     # GIF / HTML / PPTX 通用自检器
    └── selftest.py               # 包内回归测试（无需外部 PDF）
```

## 快速上手

### 1. 环境依赖

- Python 3（推荐 3.10+）
- `Pillow`、`numpy`（帧渲染、GIF 生成与位图测量）
- `pypdfium2`（PDF 取图，`extract_figures.py`）
- `python-pptx`（PPTX 生成与自检，`build_pptx.py` / `validate_pipelines.py`）

不依赖 `cairosvg`、`ffmpeg` 或无头浏览器。

### 2. 运行包内回归测试

在仓库根目录执行：

```bash
python skills/paper-figure-animation/scripts/selftest.py
```

该测试会合成一张 400×300 测试底图，完整跑通叠加与重绘两条产线 × 四种输出形态、语义断言与 `validate_config` 负例检查。

### 3. 从论文 PDF 提取图库（每篇论文只需一次）

```bash
python skills/paper-figure-animation/scripts/extract_figures.py <paper.pdf> --out figures [--dpi 400] [--doi 10.xxxx/xxxxx]
```

产物保存在 `figures/<论文短名>/` 下：
- `fig01.png` … `figNN.png`：单图裁切（默认 400 dpi，保留原图题注；同号重复自动加 `_2` / `_3` 数字后缀）
- `manifest.json`：记录 `pdf_sha256` 与每张图的 `id`、`page`、`bbox_pt`、`png`、`status`（`ok` / `small` / `review` / `failed`）

常用参数：
- 相同 PDF（`sha256` 一致）会自动复用，不再重复渲染；
- PDF 版本变化时需显式加 `--force` 才允许全量重建；
- 单图人工兜底裁切：

```bash
python skills/paper-figure-animation/scripts/extract_figures.py <paper.pdf> --figure 3 --page 4 --bbox l,t,r,b
```

## 输出形态与生成命令

四种形态共用同一份 `*.config.json`（推荐与产物同名保存，方便后续只改配置、直接重建）：

| 形态 | 生成命令 | 适用场景 |
|---|---|---|
| **SVG**（推荐默认） | `python scripts/build_overlay_svg.py <config.json>` | 浏览器直接观看，单文件无脚本、静态降级干净 |
| **HTML** | `python scripts/build_html_player.py <config.json> [--width 1400]` | 现场讲解，支持播放/暂停、单步切相位、倍速与快捷键 |
| **GIF** | `python scripts/build_gif.py <config.json> [--fps 8] [--width 1000]` | 群聊分享、直接拖入 PPT/飞书 |
| **PPTX** | `python scripts/build_pptx.py <config.json> [--width 1600]` | 组会正式放映，一页一相位 + 自动换片 + 循环放映 |

注：当前没有 MP4 生成器；需要视频时请改用 GIF。

## 配置文件骨架

```json
{
  "title": "Transformer 层计算流程",
  "out_svg": "output/fig01.svg",
  "duration": 12.0,
  "base_png": "figures/example-paper/fig01.png",
  "zones": {
    "mha": [40, 80, 260, 220],
    "ffn": [320, 80, 540, 220]
  },
  "rows": { "r1": 150 },
  "phases": [
    {
      "start": 0.3,
      "end": 3.0,
      "zones": ["mha"],
      "color": "#0f8b8d",
      "caption": "① 注意力层并行计算",
      "sweep": true
    },
    {
      "start": 3.0,
      "end": 6.0,
      "zones": ["ffn"],
      "color": "#6b4fbb",
      "caption": "② 前馈网络逐位置变换",
      "arcs": [{ "from": [260, 150], "to": [320, 150], "bend": -0.3 }],
      "flow": { "row": "r1", "dir": "lr", "count": 3 }
    }
  ],
  "takeaway": "总结：两阶段协同完成单层表示更新。",
  "note": "原图底图 + 叠加层",
  "footer": "Fig. 1"
}
```

- **产线 A（原图叠加）**：提供 `base_png`；可选 `image_height`。
- **产线 B（矢量重绘）**：省略 `base_png`，改填 `canvas: {"w": ..., "h": ...}`、`boxes`、`labels` 与 `style`（`S1` 学术线稿 / `S2` 极简扁平 / `S3` 深色科技 / `S4` 教学白板）。
- 每个相位支持的动画原语：`zones` 高亮框、`sweep` 扫描带、`arcs` 贝塞尔连线生长、`flow` 流动光点。

## 产物自检

```bash
# SVG（传入 --img-height 可校验叠加层未越出底图区域）
python skills/paper-figure-animation/scripts/validate_svg.py output/fig01.svg --img-height 1100

# GIF / HTML / PPTX（按扩展名自动分派）
python skills/paper-figure-animation/scripts/validate_pipelines.py output/fig01.gif
python skills/paper-figure-animation/scripts/validate_pipelines.py output/fig01.html
python skills/paper-figure-animation/scripts/validate_pipelines.py output/fig01.pptx
```

## 已知限制

- **SVG**：PowerPoint 等部分查看器不播放 SVG 内部 SMIL 动画，仅显示干净静态底图；无暂停按钮与 `prefers-reduced-motion` 支持（需要暂停请用 HTML）。
- **HTML**：播放器页面外框固定为浅色（选 `S3` 深色科技时仅底图本身为深色）。
- **GIF**：默认 `8 fps × 12s ≈ 450 KB / 1000px 宽`；文字不可选中。
- **PPTX**：每页取相位中点的代表帧（非连续时间轴动画），字幕渲染在图片内不可直接编辑；自动换片依赖 `<p:transition advTm>`，个别阅读器可能忽略。
- **重绘生成器**：目前仅支持“模块框 + 居中文字”作为静态底图元素；箭头、分组框、图例与多面板需手工补 SVG。

## 安装与维护

- 在客户端的 **Settings → Skills → Local Skills** 中指向本目录即可导入。
- 每次修改工作区文件后需重新导入快照才会生效。
- 发布或修改后，请先运行 `scripts/selftest.py` 确认全部断言通过。

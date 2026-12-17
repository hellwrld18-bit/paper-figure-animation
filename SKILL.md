---
name: paper-figure-animation
description: Turn one specific figure from an academic paper into a looping animation that helps readers understand the paper's mechanism. Use when the user points at a figure (by number, page, screenshot or PDF crop) and asks to animate it, make it dynamic, add motion, or make it "动起来". Run the three-question intake (skipping anything already specified) and judge animation-worthiness; if the figure is already at hand, surface the suitability verdict before or alongside the intake, so the user never answers questions for an unusable figure. Do NOT trigger for drawing a new static figure, styling a figure with no motion, or quantitative result plots that carry no temporal narrative.
---

# paper-figure-animation

把论文里**某一张指定配图**变成循环动画。目标不是炫技，是让读者更快看懂这张图在讲什么。

## 0. 三问入口（先查图库，再问，不要猜）

**先查图库，再问。** 若 `figures/<slug>/manifest.json` 里已经有这张图，直接用现成裁切，**不要**再要用户上传 PDF；图库没有才需要文件，而且只补缺的那一张。规则见 `references/figure-cache.md`。

用户指定图之后，**立刻**用一次选择题把三件事问清（一次调用、三问并列，减少往返）：

| 问 | 选项（第一个为推荐） |
|---|---|
| **① 输出形态** | **纯动画 SVG（推荐）** · 交互式 HTML · GIF · PPTX 分步动画 |
| **② 底图策略** | 原图底图 + 叠加层 · 重绘（学术线稿）· 重绘（极简扁平）· 重绘（深色科技）· 重绘（教学白板） |
| **③ 时长** | 8 秒（极简）· 12 秒（推荐，5–6 个阶段）· 20 秒（含讲解停顿）· 30 秒（含结论回放） |

四种形态 × 两种底图策略**全部可用**（重绘底图会先渲染成位图再进 GIF/PPTX/HTML）。**MP4 没有生成器**——用户要 MP4 时建议改用 GIF，不要口头承诺。

规则：
- 用户在原始请求里**已经说明的项直接跳过**，只问缺的，并在开始前复述一句"我按 X/Y/Z 做"。
- 用户什么都不选（全部跳过）→ 用推荐组合 `SVG + 原图底图 + 12s`，并明确告知这是默认值。
- 用户选了"重绘"才需要风格；选"原图底图"时忽略风格项。
- **多图请求**（"把 Fig.3、5、10 都做一下"）：三问只问**一次**，答案应用到全部；交付时给一张汇总表（每张图的文件、形态、状态）。不逐图重复提问。
- **用户顺带说了用途**（组会 / 发群 / 自学 / 投屏）：不为此新增提问，直接据此调字幕详略与形态建议（组会→停顿长些；发群→GIF；投屏→S1/S2 浅色，投影仪亮度不足时 S3 深色会糊，见 `references/style-presets.md`）。
- **不要**在提问前先分析图怎么画；先拿到三问答案。
- **取图与三问互不阻塞**：拿到 PDF 就先按 §1.1 取图，三问照常问；两件事都要在生成前完成。

## 1. 取图与测量

### 1.1 用户提出做图请求时：一次取完，之后不再要文件

**铁律：同一篇论文只上传一次。** 但**只有做图请求才触发建库**——用户只是读论文、没提做图时，不要顺手渲染全本 PDF（大论文的开销不小）；可以提一句"要做图的话说一声，我先把图库存好"：

1. 用户**点名某张图**要做成动画（无论给的是 PDF、截图还是图号）；
2. 用户发来 PDF **并**点名了其中的图。

```bash
python skills/paper-figure-animation/scripts/extract_figures.py <paper.pdf> --out figures [--dpi 400] [--doi 10.xxxx/xxxxx]
```

产物结构：

```
figures/<论文短名>/            # 小写 + 保留 Unicode 词字符（含中文）+ 截断 40 字符
├── manifest.json              # paper.pdf_sha256 + figures[]：id / label / caption / page / bbox_pt / png / size_px / sha256 / status
└── fig01.png … figNN.png      # 单图（默认 400 dpi），含原图题注，可反复复用
```

复用规则（照表判断，不要每次重新问用户）：

| 情况 | 动作 |
|---|---|
| manifest 存在且 `pdf_sha256` 与本次文件一致 | 直接复用，**不再要文件** |
| sha 不一致（换了版本/相机版） | 提示"检测到文件已变"，问是否重建，不擅自覆盖 |
| 换了另一篇论文 | 新建 `<slug>` 目录，互不干扰 |
| 图库缺、但这次拿到了 PDF | 静默跑一遍全量取图，再继续当前任务 |
| 图库缺、没有文件、只差一张 | 只要**一张截图或该页**，不要让用户整篇重传 |
| 用户给的图号不在 manifest | 先排除是不是 Table；不是就说明"该图未收录"并请确认图号 |

取完**必须**回一句：**"已把 N 张图存入 `figures/<slug>/`，之后直接说图号即可，不用再传 PDF。"**
`status` 为 `small` / `review` / `failed` 的当场点出是哪几张、需人工确认——绝不默默用错图。

完整字段说明、取图算法与边界见 `references/figure-cache.md`。

### 1.2 单图精测（每张图照做）

1. 取图：命中图库直接读 `figNN.png`；未命中才从 PDF 裁（整页渲染后裁切，**不要**用渲染器的 crop 参数，该版本会报 `Crop exceeds page dimensions`），400–600 dpi，裁掉页边正文但**保留图内图例与图题**。
2. 测量：在裁出的位图上用像素投影测每个元素框的边框列/行，得到精确坐标；有底色的元素（如高亮块）用颜色阈值单独提取，交叉校验。
3. 复核：先用测量出的坐标在底图上画一遍**静态**叠加（PIL），看图确认贴合，再写动画。至少看一轮，宁可多改一次坐标。

细节与已知坑见 `references/toolchain-gotchas.md`；图库格式、失效判定与兜底见 `references/figure-cache.md`。

## 2. 适配性判定（决定后面走哪条产线）

**判定顺序看图在不在手**：图已在手（图库命中或已收到 PDF）就**先定档再问三问**——不适合时直接说明并给替代，别让用户白答一轮；没图时先问三问，拿到图后立刻补定档。判完把结论一句话告诉用户。判定口径与逐图示例见 `references/suitability.md`。

| 档 | 特征 | 原图叠加能做什么 | 处理 |
|---|---|---|---|
| **适合** | 有过程/时序：数据流、前向反向、offload 换入换出、时间轴甘特、状态机、并行切分、请求生命周期 | 逐元素点亮、连线生长、光点流动 | 两条产线都行 |
| **勉强** | 静态结构图、层叠架构图、对比柱、表格式图例 | 只能加高亮与顺序引导 | 优先重绘；原图叠加需告知"动作有限" |
| **不适合** | 单张照片/截图、纯公式推导、散点/密度/结果曲线、本身就是实验结果的图 | 加不出信息增量，只是让曲线抖一下 | 见下条规则 |

**不适合时的两条规则（必须严格遵守）**
- 用户选了**重绘**：允许按论文正文**扩展**——补出图里没画的时间维度（前向→反向、D2H→H2D）、补出缺失的数据流、补出"改前/改后"对照。**扩展的证据链**：先在交付文本里记录出处（章节号、页码或引一句原文），再动手画；找不到出处的元素一律不画，并向用户说明"这一笔论文里没有依据"。扩展必须标注"本图在原图基础上按 §X 扩展"。
- 用户坚持**原图底图**：直接提示"这张图不适合做成动图"并说明理由（例如：它是结果曲线，时间维度已在横轴里，动起来没有信息增量），然后给出替代：改做重绘扩展 / 只做局部强调（放大+标注）/ 不做。
- **不要**为了交付而硬做一个没有信息增量的动画。

## 3. 产线 A：原图底图 + 叠加层

底图原样内嵌（base64，单文件），动画**只加不改**：高亮环、聚光填充、连线生长、流动光点、字幕条。

- 底图为位图，因此**不能**改原图文字、不能换语言；这一点要在交付时讲明。
- 叠加层元素统一挂 `class="ov"`，自检时校验它们全部落在底图区域内。
- 原图自带的图例、图题保留；中文说明放在图外的字幕条里，不覆盖原图。
- 适合：用户在意"和论文一模一样"、需要在组会上说"这就是论文那张图"。

## 4. 产线 B：重绘 + 风格预设

- **工具**：`scripts/build_overlay_svg.py <config.json>`——`base_png` 缺省、改用 `boxes`/`labels` 渲染矢量底图即为重绘产线；相位内可用 `arcs`（贝塞尔连线生长）、`sweep`（扫描带）、`flow`（流动光点）三种动画原语。
- **风格已参数化**：配置里写 `"style": "S1"|"S2"|"S3"|"S4"`（学术线稿 / 极简扁平 / 深色科技 / 教学白板），背景/框体/描边/文字色全部由预设接管；色板细节见 `references/style-presets.md`，强调色仍由各相位 `color` 控制。
- **能力边界（诚实声明）**：生成器目前只支持"模块框 + 居中文字"这一种静态元素；箭头、分组框、图例、多面板结构不在配置项内，需要时手工补 SVG。`style-presets.md` 中的箭头样式、发光、马克笔底纹是**手工绘制的指导**，不是生成器功能。
- 重绘要**忠实于图的结构关系**，可以简化装饰，不可改变连接语义；改绘需在图脚注明"教学改绘，非论文原图；结构关系取自 §X 与 Fig.Y"。
- 适合：需要中文标注、需要放大投屏、需要在图上加论文里没有的对照。

## 5. 动画设计原则（所有产线共用）

1. **一图一对比**：整段动画只服务一个对比或一条因果链（如"token-wise 并行 vs cross-token 同步"）。出现第二个主题就砍掉。
2. **相位化**：把时间切成 4–6 个相位，每个相位高亮一个元素组，配一条字幕；相位之间不要重叠语义。
3. **文字极简**：每条字幕 ≤ 24 个汉字，最多 6 条 + 1 句结论；图上不写句子，只写短语。术语保留原文（如 token-wise / D2H）。
4. **首尾闭合**：结尾留 0.5–1s 静止，并给一句总括；循环重播不突兀。
5. **静态降级**：所有动画元素初始 `opacity=0`，不支持动画的查看器（PowerPoint、部分预览器）看到的是干净的原图/静态图。
6. **可读性**：叠加描边 ≥ 3px、聚光填充 ≤ 0.12 不透明度；字幕字号在图宽的 1.1% 左右。

## 6. 输出形态与技术路线

各形态的可行做法、限制与降级路径见 `references/output-formats.md`。要点：

- **SVG**：`scripts/build_overlay_svg.py <config.json>`，SMIL 声明式、无 `<script>`、单文件自包含。局限：无限循环，**无暂停**（讲解需停顿时请改选 HTML）；无 `prefers-reduced-motion` 支持，可访问性敏感场合用 HTML。
- **HTML**：`scripts/build_html_player.py <config.json>`，单文件、播放/暂停/单步/倍速、空格与方向键。
- **GIF**：`scripts/build_gif.py <config.json> --fps 8 --width 1000`，逐帧 PIL 绘制（不依赖 SVG 栅格化），可拖进 PPT/飞书；文字不可选中。
- **PPTX**：`scripts/build_pptx.py <config.json> --width 1600`，一页一相位 + 结论页，每页换片时长取该相位在配置里的时长；已设放映循环（`<p:showPr loop="1"/>`）。**字幕画在图片里，幻灯片内没有可编辑文字**；自动换片写的是 `<p:transition advTm>`，个别阅读器可能忽略——交付时建议人工放映确认一次。
- 四种形态共用同一份配置骨架与 `scripts/overlay_frames.py`（含 sweep / arcs / flow 动画原语与 glyph / note / footer），换形态只换一行命令。已知差异只有两处：**PPTX 是"相位代表帧"**（每相位取中点时刻的一帧，不是连续时间轴动画）；**HTML 播放器界面固定浅色**（选 S3 深色科技时只有 SVG/GIF/PPTX 的字幕条跟随变深，HTML 的页面外框仍是浅色）。

## 7. 自检、交付与修改回路

交付前逐条过，缺一不交：

- [ ] 三问答案已复述，且产物与所选形态/底图策略/时长一致
- [ ] 首次见到该论文时已建好图库（`figures/<slug>/manifest.json` 存在），并已告知用户"后续不必再传 PDF"
- [ ] 用的是图库里的 `figNN.png`，而不是每次重新裁切
- [ ] 适配性档位已判定并告知用户（不适合时是否已提示）
- [ ] 时间轴相位与字幕一一对应；每条字幕 ≤ 24 汉字
- [ ] 单文件自包含（图片已内嵌，无外部依赖）
- [ ] 无 `<script>`、无事件属性、无非声明式动画（若选 SVG）
- [ ] 所有 animate 的 `dur`/`repeatCount` 齐全，`keyTimes` 严格递增且与 `values` 等长
- [ ] 叠加层未越出底图区域；文字不越框；元素不互相遮挡关键内容
- [ ] 初始状态即静态图（动画元素 `opacity=0`）
- [ ] 已用测量坐标回绘一张静态预览**目视**确认对齐
- [ ] 交付时说明：位图底图不可改字、不支持动画的查看器会显示静态版
- [ ] 自检一条命令：SVG 用 `scripts/validate_svg.py`，GIF / HTML / PPTX 用 `scripts/validate_pipelines.py`（按扩展名自动分派），不手抄检查代码

### 7.1 交付四要素

1. 文件链接（工作区路径）；
2. 打开方式一句话（SVG/HTML → 浏览器；GIF → 直接看或拖进 PPT；PPTX → 幻灯片放映）；
3. 一句话限制（位图底图不可改字、PPT 不播 SVG 动画、不支持动画的查看器显示静态版）；
4. 邀请修改："要改字幕、颜色或节奏，说一声即可"——**主动邀请迭代**，用户多半不会自己开口。

### 7.2 修改回路（配置即资产）

- 每个产物旁存一份 **`*.config.json`**（生成器的输入，与产物同名），交付话术里点明路径。
- 用户说"字幕太长 / 换深色 / 慢一点 / 加一个相位"→ **不重问三问**：改配置里的对应字段，重建，重新自检，只回一句改了什么。
- 只有**换形态**（SVG→GIF）或**换底图策略**（叠加→重绘）才回到三问，且只问变的那一项。
- 图库里的源图若与上次不同（用户换了 PDF 版本），先走 §1.1 的 sha 校验，再进修改回路。

## 8. 提速（每张图都适用）

生成慢通常不是因为动画复杂，而是重复动作。按收益排序，详见 `references/speed-recipes.md`：

1. **写配置，不写脚本**：用 `scripts/build_overlay_svg.py <config.json>`，zones / phases / 字幕 / 颜色全在 JSON 里，改一轮只改几行。**不要**每张图重写一个 build 脚本。
2. **一次整页探位**：先渲染整页缩略图一次看全（图在哪、有无别图残线、右侧有没有被栏切），定好 `L/R/TOP/BOT` 再裁一次；`bbox_pt` 记进 manifest 复用。**禁止**"裁→看→再裁"的三次循环。
3. **底图 400 dpi 起**（要放大投屏才 600）：400 dpi 体积约为 600 dpi 的 44%（实测 115 KB vs 315 KB），base64 后 SVG 小一半。
4. **图库命中直接读**（§1.1）：省掉渲染、定位、裁切整段。
5. **相位模板照抄**：层结构 / offload / 时间轴 / 并行切分四类图的相位表已备好，不要从零想节奏。
6. **自检一条命令**：SVG 用 `scripts/validate_svg.py <svg> --img-height <底图高>`；GIF / HTML / PPTX 用 `scripts/validate_pipelines.py <file>`（按扩展名分派）。
7. **发布别撞车**：`expected_version` 直接抄收据，别手打；**同名文件（不同目录的 `SKILL.md`）不要放同一批 publish**，会报 `ARTIFACT_DUPLICATE_TARGET`。
8. **多图批处理**（已实测）：同一论文的多张图在一个 Cell 里循环生成、逐个校验（生成 → validate → 打印汇总），只做一次目视复核。GIF 要注意：相位内帧全同时 PIL 会去重，`build_gif.py` 已做显式合并并打印 `total_ms`，交付前核对总时长正确。

目标节奏：**1 轮生成 + 1 轮目视**（查图库 → 量 zones → 写 config → build → validate → 目视 → 发布）。

## 9. 维护

- **包内回归测试**：`python skills/paper-figure-animation/scripts/selftest.py`——不依赖任何论文，合成底图 + 跑两条产线 × 四形态 + 全部自检器；全绿才算改完。结构校验另用 `python skills/_validation/figure-animation/check_skill.py skills/paper-figure-animation`。
- **改完要重新导入**：导入的是快照，工作区改了不会自动生效；在 Settings → Skills → Local Skills 重新指向本目录。
- **同名文件（不同目录的 `SKILL.md`、`layout.json`）不要放同一批 publish**，会报 `ARTIFACT_DUPLICATE_TARGET`。
- **产线成熟度**：四种形态均已实跑通过（SVG / HTML / GIF / PPTX，`selftest.py` 可在包内复现）。已知差异：SVG 仍是最稳的默认；GIF 体积随帧数线性增长（8 fps × 12s ≈ 450 KB / 1000px 宽，实测口径）；PPTX 依赖 `python-pptx`（本机可用），自动换片通过注入 `<p:transition advTm>` 实现，个别阅读器可能忽略。首次使用某形态前仍先确认依赖与字体。
- **核查单不可用时**（文件缺失、离线不可读）：按本文件已写明的默认规则继续，并明确告知用户"哪份清单不可用、因此退回默认参数"，严禁虚构清单内容或假装已加载。

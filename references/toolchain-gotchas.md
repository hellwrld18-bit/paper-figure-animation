# 工具链与已知坑（本机实测，2026-12）

## 环境事实

| 组件 | 状态 | 说明 |
|---|---|---|
| 托管 Python Cell | 可用 | 已装 `pypdfium2`、`PIL`、`numpy`、`matplotlib`、`pyyaml` |
| `cairosvg` | **不可用** | 不在托管包内 → 不能把 SVG 栅格化成 PNG |
| ffmpeg / gs / mutool / pdftocairo / magick / inkscape | **均无** | 不能转视频、不能命令行裁 PDF |
| 浏览器（Chrome/Edge） | 命令行探测不到 | 不能用 headless 截图验证 SVG |
| shell `python` | 3.12.13，可用 | 但**写不进工作区**（见下） |

## 写入路径：这是最容易卡住的地方

- 托管 Cell 的 `authorized_workspace` 模式会失败：`PYTHON_WORKSPACE_NOT_READY … workspace_write_owner_missing`。
- `pwsh` 以读写模式启动同样失败：`WORKSPACE_COMMAND_START_FAILED … win32=5`。
- **可行路径**：`isolated_cell` + 在 cell 内写 `output/xxx`，交付收据会把文件落到工作区 `output/` 下。
  - 覆盖已存在的同名文件时，输入里必须带 `expectedVersion`（形如 `<sha256>:<bytes>`），否则报 `FILE_VERSION_CONFLICT`。
  - `pwsh read_only=true` 可以读、可以跑校验脚本，只是不能写。

## PDF 取图（pypdfium2）

- `page.render(scale=..., crop=(l,b,r,t))` 在实测版本会抛 `ValueError: Crop exceeds page dimensions`，两种坐标顺序都失败。
  **改用**：整页 `render(scale=400/72)` → PIL 裁切。
- `page.get_objects()` 能拿到 122 个 path 对象，但 `get_bounds()` 的坐标系与页面不一致（用页面坐标过滤会得到 0 个命中）。
  **改用**：在渲染出的位图上做像素测量（见下）。
- 文本检索：`textpage.search(text)` 返回一个 searcher（不可迭代）；`.get_next()` 返回 `(起始索引, span)`；`get_rect(i)` 只接受单个索引，且**必须先调用 `count_rects()`**。
  实测对图内标签（`MHA/GQA`、`Norm`）检索为空，不要依赖它定位图元。

## 位图测量（替代 CAD 级提取）

1. 竖向边框：取图的纵向工作带（如 `y` 在画布 36%–82%），统计每列"暗像素（RGB 和 < 330）"数量；超过带高 55% 的列即边框列；相邻列合并取均值。
2. 横向边框：对每个候选 x 区间，统计每行暗像素数 ≥ 区间宽 75% 的行，取最小/最大值即框的上下边。
3. 底色块：`R>235, 195<G<240, 160<B<215` 可提取橙色高亮块，用于交叉校验框位置。
4. 圆形符号（⊕）：沿主干中线取该行暗像素的短游程，最左与最右两个游程即圆的左右边；半径 ≈ 距离一半（本例实测 29px，一开始凭目测写 68 导致圈太大）。

## 与 Visual 的一致性验证（关键）

没有 SVG 栅格化能力，就用**同一套坐标回绘位图预览**：用 PIL 把最终的高亮框、连线、圆环按最终数值画到底图副本上，存成 PNG，再用图像查看工具目视。这样验证的是"坐标对不对"，而不是"SVG 序列化对不对"；后者靠结构自检（XML 解析、`keyTimes` 递增、元素计数、越界检查）覆盖。**交付时要如实说明这两层分别验了什么。**

## Cell 与交付层的新坑（2026-12 实跑补充）

1. **同名覆盖可能被版本守卫死锁**：对已存在的工作区文件，Cell 必须带 `expectedVersion`；但个别旧文件即使锚点与 check 结果完全一致，仍反复报 `FILE_VERSION_CONFLICT`（同批其他文件却能成功，原因未定位）。**兜底：换新文件名（加 `_v2`）交付，不要在同一锚点上反复重试**；旧文件留作历史版本。
2. **Cell 输入别名没有扩展名**：`CELL_INPUTS["xxx"]` 的路径不含 `.py`/`.png` 后缀，`os.path.basename` 拿到的是别名；复制时必须写显式目标文件名。
3. **kernel 复用会命中旧模块**：改了 `overlay_frames.py` 这类被 import 的共享模块后，重跑前先 `sys.modules.pop(模块名, None)` 并清掉旧 `sys.path`，否则执行的还是旧代码——症状是"明明改了却报一模一样的错"。
4. **runpy + sys.exit**：脚本末尾 `sys.exit(main())` 会让 `runpy.run_path` 抛 `SystemExit`，调用侧要 try/except。
5. **pypdfium2 文本 API 的正确用法**（重要更正）：
   - 无 `page_count` 属性，页数用 `len(doc)`；
   - `count_rects()` / `get_rect(i)` 给的是**行段**而非字符，**不能**与字符索引配对；
   - 正确做法：`get_text_range()` 拿全文 → 正则找 `Figure N.` → `get_charbox(char_index)` 定位；
   - 题注必须"行首"过滤（前一字符是 `\n`），否则正文里 "shown in Figure 1" 会被误认成题注。

## SMIL 细节

- 时间窗口通用写法：`keyTimes = [0, s/T, s/T+0.0015, e/T-0.0015, e/T, 1]`，`values = [base, base, peak, peak, base, base]`。
- `e` 恰等于循环时长时，`e/T = 1` 会与末位 1.0 重复 → **钳到 0.9995**。
- 描线动画：`stroke-dasharray="L"` + 动画 `stroke-dashoffset` 从 `L` 到 `0`，读起来像"连线生长"。
- 单文件内嵌位图：`<image xlink:href="data:image/png;base64,...">`；**不要同时写 `href` 与 `xlink:href`**，会把 base64 复制两遍，文件体积翻倍。

## 交付前的最小自检集合

XML 可解析 · 无 `<script>` · 无事件属性 · 无 `@keyframes` · animate 的 dur/repeatCount 齐全 · keyTimes 严格递增且与 values 等长 · 叠加层不越出底图区 · 高亮环/连线数量与设计一致 · 文件字节数合理（内嵌 1500px 宽 PNG 时约 160–320 KB）。

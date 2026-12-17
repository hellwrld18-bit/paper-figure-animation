# 图库：一篇论文只取一次图

## 为什么

同一篇论文常要连做多张动图。若每次都要求用户重新上传 PDF：
- 附件授权按"轮"生效，隔一轮就失效，用户要反复上传同一个文件；
- 每次都重复渲染、裁切、定位，浪费等待时间，且容易出现两次裁切不一致。

所以约定：**用户提出做图请求时（点名图号 / 发来 PDF 并点名其中的图）就把全部配图取完存好**（只读论文不建库），之后所有配图工作都从图库取。

## 目录结构

```
figures/
└── <论文短名>/                    # 例：bytescale-2048k
    ├── manifest.json
    ├── fig01.png … figNN.png      # 单图裁切（默认 400 dpi）
    └── _pages/                    # 可选：整页缩略图，便于人工核对页与图的对应
```

`<论文短名>` 规则（`slugify` 的实际行为）：标题小写、**保留 Unicode 词字符（含中文）**、其余字符转 `-`、截断到 40 字符。**注意：不追加 DOI 后缀**——两篇标题相近的论文可能撞名，撞名时手工改 manifest 所在目录名即可。

## manifest.json 字段

```json
{
  "paper": {
    "title": "ByteScale: Efficient Scaling of LLM Training with a 2048K Context Length …",
    "doi": "10.1145/3718958.3754352",
    "pdf_sha256": "…",
    "pages": 14,
    "extracted_at": "2026-12-15T10:20:00Z",
    "extractor": "extract_figures.py v2"
  },
  "dpi": 400,
  "figures": [
    {
      "id": 1,
      "label": "Figure 1",
      "caption": "Figure 1. the Architecture of Transformer layer",
      "page": 2,
      "bbox_pt": [305, 50, 585, 160],
      "png": "fig01.png",
      "size_px": [2067, 1100],
      "bytes": 315892,
      "sha256": "…",
      "kind": "vector",
      "status": "ok"
    }
  ]
}
```

`status` 取值：`ok` / `small`（裁切过小，需人工确认）/ `review`（疑似跨栏）/ `failed`（定位失败）。`failed` 的兜底：按 manifest 里的页码渲染该页整页图，人工目测框出坐标后运行 `extract_figures.py <pdf> --figure N --page P --bbox l,t,r,b` 直接按手工坐标裁（pt，页顶原点）；`--figure N` 只重建该图，全量重建加 `--force`。

## 取图算法（extract_figures.py v2）

1. 逐页取全文 `get_text_range()`，正则匹配 `(Figure|Fig\.|图)\s*([A-Za-z]?\d+)`（支持中文"图 1"与补充材料 Figure A1）且**位于行首**；
2. 命中后取**所在段落**（空行截断，上限 600 字符）：段落超长、或编号后紧跟 shows/describes 等叙述动词 → 按正文引用处理；多行题注不会丢后半段；
3. 题注位置用 `get_charbox(char_index)` 逐字符求包围盒（**不要**用 `count_rects()+get_rect()`——那是行段不是字符，与字符索引配对会整体错位）；
4. **通栏判定**：题注横跨全页（宽度 > 55% 页宽），或**栏间沟槽有墨**（正文双栏之间是空白，通栏图必然跨过中线）→ 按整页裁；
5. 以题注上方为上界，用暗像素包围盒收紧裁切框；单栏裁切却越过中线 → 标 `review`，交人工确认；
6. 加 6pt 内边距，整页渲染后裁切（**不要**用渲染器的 `crop` 参数，该版本会报 `Crop exceeds page dimensions`）；
7. 写 PNG（默认 400 dpi）、记 sha256 与尺寸，汇总写 manifest。同号重复（正文与补充材料都用 Figure 3）自动加 `_2/_3` 数字后缀，不互相覆盖。

估不准时（跨栏图、题注与图分页、图内无墨的区域判定失败）标 `small` / `review` / `failed`，交人工一步确认，**不要**默默裁错。

## 复用与失效

| 情形 | 行为 |
|---|---|
| manifest 存在且 `pdf_sha256` 一致 | 直接复用，**不再要文件** |
| 同一路径的文件，sha256 不同（换了版本/相机版） | 脚本直接退出并提示加 `--force`；agent 询问用户确认后才重建 |
| 用户换了论文 | 新建 `<slug>` 目录，互不干扰 |
| 用户给的图号不在 manifest | 先看是不是表（Table N）；不是就说明"该图未收录"，请用户确认图号 |
| 图库缺失但仍拿到 PDF | 静默跑一次全量取图，再继续 |
| 图库缺失且没拿到 PDF | 只补这一张：明确只要一张截图或该页 PDF，**不要**要求整篇重传 |

## 交付时的一句话

首次取图完成后告知用户：`已把 14 页共 12 张图存入 figures/bytescale-2048k/，后续直接说图号即可，不用再传 PDF。` 这句话本身就是这个设计的价值所在。

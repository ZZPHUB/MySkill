---
name: ReadPaper
description: >
  Use when the user asks to read a paper (abstract or full text) and create a
  Chinese reading note in Zotero, with page links back to the original PDF.
  Text PDFs are extracted; image/scanned pages are rendered to PNG and read by
  the agent directly. Trigger on: "读一下这篇论文", "读全文", "读摘要",
  "写笔记放到 Zotero", "精读笔记", "论文笔记", "扫描版 PDF", "图片 PDF",
  "read this paper and take notes", "make a Zotero note", "reading note with
  page references", "scanned PDF", "image-based PDF".
---

# ReadPaper：读论文并写带原文索引的 Zotero 笔记

把“定位 PDF → 判断文本/图片 → 抽取或识图 → 建页码映射 → 写中文笔记 →
校验链接 → 写入 Zotero”做成可重复流程。

## 命名约定

- 本项目自己的变量、函数、类、常量、文件名：**大驼峰**（PascalCase）。
- 目录：`Scripts/`、`References/`、`ReadPaper/`。
- 唯一例外：`SKILL.md` 必须精确叫 `SKILL.md`，这是 OpenCode 的硬性要求。
- 外部契约保持原样：Zotero API 字段/HTTP 头（`itemType`、`parentItem`、
  `note`、`tags`、`Zotero-API-Key`、`Zotero-Server-ID`）、Python/Swift
  标准库名、PDFKit 名称、CLI 参数拼写（如 `--html-file`）。

## 适用场景

- 论文已在 Zotero 里，且有 PDF 附件；需要中文摘要、精读笔记或结构化总结。
- 用户给出 DOI/标题，需要先入库再写笔记。
- 用户强调“能索引到原文”“要页码”“要能跳回 PDF”。
- PDF 可能是文本型、扫描型或混合型。

不适用：纯文献综述、跨论文对比（用 `ztp-review`）；找新论文入库
（用 `ztp-research`）。

## 前置条件

1. Zotero 7 或 10 正在运行。
2. 已开启本地 API：Zotero → 设置 → 高级 → 勾选
   “Allow other applications on this computer to communicate with Zotero”。
3. 论文在 Zotero 中有 PDF 附件。没有 PDF 时，只能做元数据/摘要级笔记，
   并在笔记开头注明。
4. 首次使用运行一次授权：

```sh
python3 Scripts/ZoteroNote.py setup
```

Zotero 会弹出授权窗口，选择 **Always Allow**。凭证保存在
`~/.config/opencode/ZoteroLocalApi.json`（权限 600），不会写进笔记。

## 工作流

### 1. 定位条目和 PDF 附件

```sh
python3 Scripts/ZoteroNote.py find --item <ParentItemKey>
```

记下：

- `ParentItemKey`：论文条目 key
- `AttachmentKey`：PDF 附件 key
- `PdfPath`：PDF 本地路径

如果只知道 DOI/标题：

```sh
python3 Scripts/ZoteroNote.py search --query "10.1016/j.cma.2026.118842"
```

### 2. 判断每页是文本还是图片

```sh
swift Scripts/PdfTool.swift check "<PdfPath>"
```

输出 `Page / Chars / Status`。按 `References/PdfReadingPipeline.md` 的规则：

- `Text`：直接提取。
- `Image` / `Garbled`：渲染 PNG，让 agent 读图。

### 3. 文本页提取，图片页渲染

```sh
# 文本页
swift Scripts/PdfTool.swift extract "<PdfPath>" 1 19 > "<TextFile>"

# 图片页（只渲染有问题的页）
swift Scripts/PdfTool.swift render "<PdfPath>" "<OutDir>" 5 5 150
```

图片页用 `read` 工具读取 `<OutDir>/Page-005.png`，每次 2–3 页。只转写需要的
部分，不要逐字抄整页。

**如果 `read` 失败**：停止，告诉用户当前模型不支持图片输入；不要猜、
不要伪造、不要改用 OCR。

### 4. 建立“章节 → 页码”映射

```sh
python3 Scripts/ZoteroNote.py page-map --text "<TextFile>"
```

输出 `Section / Level / StartPage / EndPage / Title`。这张映射决定笔记里每个
小节和每条结论的页码引用；不要凭印象写页码。

### 5. 写中文笔记（HTML）

使用 `References/NoteTemplate.md` 的结构。默认详细精读版：

1. 论文信息与一句话结论
2. 研究背景与问题
3. 方法链条
4. 关键技术/算法细节
5. 实现与工程细节
6. 数值实验与结果
7. 附录/参数分析
8. 贡献与局限
9. 关键术语
10. **原文索引**（页码链接表）

写作规则：

- 先给“一句话结论”，再展开；不要按论文段落逐句翻译。
- 每个 H2 至少有一个原文页码链接。
- 每个重要论断后面加 `（§X.Y, p. N）`，并把 `p. N` 做成
  `zotero://open-pdf/library/items/<AttachmentKey>?page=N`。
- 数字、实验配置、加速比必须和原文一致；不确定就回查页码或图片。
- 默认不写公式；用户要求时用 Unicode/纯文本写，Zotero 笔记不渲染 LaTeX。
- 引用原文只放短句，并用 `<blockquote>`；其余用转述。
- 不做个人评价，除非用户明确要求“加自己的评论/与我的研究关联”。
- 图片页在笔记末尾加“读取说明”，不要伪造逐字引文。

### 6. 校验链接和索引表

```sh
python3 Scripts/ZoteroNote.py check-note \
  --html-file "<HtmlFile>" \
  --attachment <AttachmentKey> \
  --pages <PageCount> \
  --text "<TextFile>"
```

检查：

- attachment key 是否正确
- `?page=N` 是否在 1..PageCount 范围内
- 每个 H2 是否至少有一个原文链接
- 是否有“原文索引”表
- `<blockquote>` 引文是否能在对应页的文本层中找到（图片页会提示人工核对）

有 `INVALID_LINKS` 或 `HAS_INDEX_TABLE=False` 时，先修 HTML，再继续。

### 7. 写入 Zotero 子笔记

先 dry-run：

```sh
python3 Scripts/ZoteroNote.py note \
  --parent <ParentItemKey> \
  --html-file "<HtmlFile>" \
  --tags gpu isph multigrid note \
  --dry-run
```

确认后去掉 `--dry-run`。脚本会：

1. 读取本地 API key。
2. `POST /api/users/0/items` 创建 `itemType: "note"`、`parentItem` 为论文条目的子笔记。
3. GET 回读，确认笔记存在、标签和父项正确。
4. 输出 `zotero://select/library/items/<NoteKey>`。

### 8. 交付

回报：

- 笔记 key
- 父条目 key
- 字数、章节数
- PDF 链接示例
- 哪些页是文本读取、哪些页是图片识图
- `check-note` 的校验结果

## 原文索引级别

| 级别 | 做法 | 适用 |
|---|---|---|
| L1 页码引用 | 文字里写 `(§4.2, p. 8)` | 最轻量 |
| L2 页码深链 | 每个页码做成 `zotero://open-pdf/...?page=8` | 默认，推荐 |
| L3 高亮/批注链接 | 在 PDF 里建 annotation，再链到 `?annotation=<Key>` | 用户明确要求逐句高亮时 |

L3 需要准确的 `annotationPosition`（页面坐标和 rects），没有坐标时不要伪造，
退回 L2。创建 annotation 前先征得用户同意。

## 硬性规则

- 不直接改 `zotero.sqlite`；只用 Local API。
- 不把 API key 写进笔记、日志或 skill 文件。
- 不伪造页码、DOI、作者、实验数字或图片页文字。
- 没有 PDF 时明确标注“仅元数据/摘要级笔记”，不要假装读全文。
- 不下载闭源 PDF 绕过出版社限制；让用户提供或使用机构访问。
- 不使用 OCR；图片页只让 agent 直接识图。
- 图片识图失败就停止，不要猜测。
- 创建 PDF 高亮/批注前先征得用户同意。

## 支持文件

- `Scripts/PdfTool.swift`：`check` / `extract` / `render`。
- `Scripts/ZoteroNote.py`：`setup` / `search` / `find` / `page-map` /
  `check-note` / `note` / `append-index` / `get-note`。
- `References/NoteTemplate.md`：中文笔记 HTML 模板 + 原文索引表。
- `References/ZoteroLocalApi.md`：Local API 端点、鉴权、笔记写入、PDF 深链。
- `References/PdfReadingPipeline.md`：文本/图片决策树、识图与页码规则。

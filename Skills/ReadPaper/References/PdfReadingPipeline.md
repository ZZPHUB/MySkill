# PDF 读取管线：文本优先，图片兜底

目标：尽量提取文字；提取不到时，把页面渲染成 PNG，让 agent 直接识图。
**不使用 OCR。**

## 1. 先判断每页类型

```sh
swift Scripts/PdfTool.swift check "<PdfPath>"
```

输出：

```text
Page    Chars   Status
1       3306    Text
2       0       Image
3       42      Image
4       1800    Garbled
```

判断规则：

- `Chars < 80` → `Image`，页面基本没有文本层。
- 替换字符比例 > 5% → `Garbled`，文本层不可信。
- 单个字符占比 > 50% 且字符数 > 200 → `Garbled`，通常是字体编码问题。
- 其余 → `Text`。

混合型 PDF 只渲染 `Image` / `Garbled` 的页；`Text` 页继续用文本。

## 2. 文本页：直接提取

```sh
swift Scripts/PdfTool.swift extract "<PdfPath>" 1 19 > "<TextFile>"
```

输出以 `===== PAGE N =====` 分页。N 是 PDF 页索引。

大论文分页提取，避免一次输出过长：

```sh
swift Scripts/PdfTool.swift extract "<PdfPath>" 1 5  > "<TextFile>"
swift Scripts/PdfTool.swift extract "<PdfPath>" 6 10 >> "<TextFile>"
```

## 3. 图片页：渲染 PNG，让 agent 读

```sh
swift Scripts/PdfTool.swift render "<PdfPath>" "<OutDir>" 5 5 150
```

输出：

```text
5    <OutDir>/Page-005.png
```

- 默认 150 DPI；如果小字/公式看不清，重渲染为 200 或 250 DPI。
- 文件名固定为 `Page-001.png`、`Page-002.png`……
- agent 用 `read` 工具读取 PNG，每次 2–3 页，不要一次塞太多。
- 只转写需要的部分：摘要、方法、关键实验、结论；不要逐字抄整页。

示例：

```text
read <OutDir>/Page-005.png
read <OutDir>/Page-006.png
```

### 读图失败怎么办

如果 `read` 返回“不支持图片输入”或图片无法解析：

1. **停止**，不要猜测页面内容。
2. 告诉用户：当前模型不支持图片输入，需要换用支持视觉的模型，或提供可提取文字的 PDF。
3. 不要退回 OCR，也不要编造文字。

## 4. 建章节 → 页码映射

```sh
python3 Scripts/ZoteroNote.py page-map --text "<TextFile>"
```

输出：

```text
Section    Level   StartPage   EndPage   Title
Abstract   1       1           1         Abstract
1          1       1           2         Introduction
2          2       2           4         Incompressible SPH(2) method
```

规则：

- 页码来自 `===== PAGE N =====`，不是印刷页码。
- 章节编号必须连续；`32 GPUs completed...` 这类句子会被过滤。
- 如果文本层缺页（图片页），章节映射可能不完整；以图片页的实际标题为准，手动补全。
- 映射只用于写笔记和校验，不需要放进笔记正文。

## 5. 图片页的阅读策略

- **摘要/引言**：通常文字层完整，优先用文本。
- **方法/公式**：如果公式或矩阵排版复杂，即使有文本层，也建议渲染该页看图。
- **实验/表格**：数字多，优先看图核对；文本层可能把表格顺序打乱。
- **双栏 PDF**：PDFKit 可能按“左栏一段、右栏一段”交错输出；如果读起来不连贯，渲染该页看图。
- **扫描页**：整页看图；页码仍用 PDF 页索引。

## 6. 在笔记里标注读取方式

- 文本页：正常引用，`（§X.Y, p. N）`。
- 图片页：在笔记末尾加“读取说明”，例如：
  “第 5 页为扫描页，由 agent 直接识图读取，数字与单位已尽量核对。”
- 图片页的引文不要标成逐字引用；不确定时写“据图中文字，……”。

## 7. 置信度与核对

- 数字、单位、加速比、粒子数、页码：必须和原文/图片核对。
- 图片页的数字如果模糊，写“约”或跳过，不要猜。
- 公式：默认只写文字解释；用户要求公式时，用 Unicode 纯文本。
- 引文：只放短句；图片页引文不加引号，改用转述。

## 8. 不做什么

- 不使用 OCR（tesseract、Vision OCR 等）。
- 不上传 PDF 到外部服务。
- 不伪造页面文字、页码或图表数据。
- 不直接把 PDF 当文本读；先 `check` 再决定 `extract` 还是 `render`。

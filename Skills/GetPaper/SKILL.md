---
name: GetPaper
description: >
  Use when the user wants to find, download, and archive academic papers with
  their real browser. Searches Google Scholar, ScienceDirect, arXiv, Web of
  Science, CNKI or Wanfang through the browse MCP, shows the candidate table
  directly in chat, uses a short question only to collect the selected numbers,
  downloads PDFs to /tmp/GetPaper/<run>/ using the
  browser session (including DUT institutional access), proposes a Zotero
  collection, and creates items with PDF attachments through the Zotero local
  API. Trigger on: "找文献", "搜论文", "下载论文", "文献调研", "帮我找几篇关于…",
  "找一些…的文章", "把论文放到 Zotero", "download papers", "find papers",
  "add papers to Zotero".
---

# GetPaper：浏览器找文献 → 选择 → 下载 → Zotero 归档

把“多源检索 → 合并去重 → 普通消息展示结果表 → 用户选编号 → 用真实浏览器
会话下载 PDF → 读取 Zotero 分类树给出归档建议 → 用户确认 → 建条目并上传
附件”做成可重复流程。

## 命名约定

- 本项目自己的变量、函数、类、常量、文件名：**大驼峰**（PascalCase）。
- 目录：`Scripts/`、`References/`、`GetPaper/`。
- 唯一例外：`SKILL.md` 必须精确叫 `SKILL.md`。
- 外部契约保持原样：Zotero API 字段/HTTP 头（`itemType`、`parentItem`、
  `linkMode`、`Zotero-API-Key`、`Zotero-Server-ID`、`If-None-Match`）、
  Python 标准库名、MCP 工具名（`navigate`、`snapshot`、`eval`、`tabs`）。

## 适用场景

- 用户给出主题、关键词、作者或一句话研究问题，要找一批论文。
- 用户要下载 PDF 到 `/tmp`，并归档到 Zotero 的某个分类。
- 用户要补全已有条目的 PDF，或避免重复入库。
- 用户需要中文文献（CNKI/万方）或高质量索引（Web of Science）。

不适用：只读已有一篇论文并写笔记（用 `ReadPaper`）；纯文献综述写作；
需要绕过付费墙或使用 Sci-Hub 的请求。

## 前置条件

1. `browse` MCP 已连接浏览器。先调用 browse MCP 的 `status`：
   - `connected: false` → 把 `nextStep` 告诉用户，停止。
2. Zotero 正在运行，且已开启本地 API：
   Zotero → 设置 → 高级 → “Allow other applications on this computer to
   communicate with Zotero”。
3. 首次写入会请求授权：

   ```sh
   python3 ~/.config/opencode/skills/GetPaper/Scripts/ZoteroArchive.py authorize
   ```

   让用户在 Zotero 弹窗点 **Allow** 或 **Always Allow**。
4. 大连理工大学机构访问：在浏览器里已登录学校图书馆/数据库，或处在校园网/VPN。
   不要求用户把账号密码发给 agent。

## 反爬与机器人检测（硬性中断）

任何来源出现机器人检测、CAPTCHA、滑块、`unusual traffic`、
`Verify you are human`、Cloudflare/挑战页，或 403/429 且页面提示异常请求时：

1. **立即停止本轮找文献流程**：不再搜索、翻页、打开新来源或发起下载。
2. 保留当前标签页和 URL，不要关闭、不要循环刷新。
3. 用普通消息通知用户，说明：
   - 来源和 URL；
   - 页面提示/检测类型；
   - 已完成到哪一步、停在哪一步。
4. 等用户决定：手动完成验证后继续、换来源、或取消。
5. 只有用户明确说继续后，才从停下的步骤恢复；最多重试一次。
6. 禁止换 UA/IP/代理、切换账号、绕过验证，或自动改用其他来源。

登录页和付费墙不等于机器人检测；只有出现验证/拦截提示时才按本节中断。
用户同意手动处理后，再用 `handoff` 请其完成验证；handoff 结束后只继续
当前步骤，不自动扩大范围。这条规则优先于下文所有“重试 / handoff /
换来源”的建议。

## 工作流

### 0. 建运行目录

```sh
SKILL_DIR="$HOME/.config/opencode/skills/GetPaper"
RUN_DIR="/tmp/GetPaper/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN_DIR"
```

所有 PDF、`meta-*.json`、`sink.json`、`sink.log` 都放 `$RUN_DIR`。
把候选、已选、下载状态、Zotero key 记到 `$RUN_DIR/manifest.json`（可选，
但批次大时强烈建议）。

shell 工具每次调用可能是新进程，`SKILL_DIR`/`RUN_DIR` 不一定保留；
后续命令里按需重新赋值，或直接写绝对路径。MCP 工具名以当前暴露的为准：
Code Mode 下是 `tools.browse.navigate`、`tools.browse.eval` 等，普通模式下
是 `browse_navigate`、`browse_eval`。

### 1. 明确检索需求

从用户话里提取：

- 主题/关键词（中英文都保留）
- 年份范围（默认最近 5 年；用户说“经典/奠基”就不限）
- 文献类型（期刊论文、会议论文、学位论文、综述）
- 语言（中文查询默认中文文献 + 英文补充）
- 篇数（默认 10 篇候选）

只在关键信息缺失时用 `question` 问一次；不要为每个细节打断。

### 2. 选择检索来源

按查询语言和目的选 2–4 个来源，不要每次全部打开：

| 来源 | 适合 | 默认 |
|---|---|---|
| Google Scholar | 广谱发现、引用数、跨出版社 | 英文/中文都开 |
| ScienceDirect | Elsevier 全站搜索 + DUT 机构全文 | 英文默认开 |
| arXiv | 预印本、稳定 PDF | 英文默认开 |
| Web of Science | 高质量索引、引用筛选、DUT OpenURL 全文链接 | 用户要“高质量/综述/引用分析”时开 |
| CNKI（oversea） | 中文期刊、学位论文 | 中文查询默认开 |
| 万方 | 中文补充 | 中文查询默认开；滑块/验证码时停止并通知 |

用户点名某个网站时以用户为准。检索后在结果表里注明“来源”。

详细解析代码见 `References/SearchPlaybook.md`。核心入口：

- Scholar：`https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q=<query>&as_ylo=<year>`
- ScienceDirect：`https://www.sciencedirect.com/search?qs=<query>`
- arXiv：`https://arxiv.org/search/?query=<query>&searchtype=all&abstracts=show&size=50`
- WoS：`https://www.webofscience.com/wos/woscc/advanced-search`，查询编辑器填
  `TS=(...)`，点 Search。
- CNKI：`https://oversea.cnki.net/kns8s/defaultresult/index?kw=<query>`
- 万方：`https://s.wanfangdata.com.cn/paper?q=<query>`

### 3. 合并、查重、展示

1. 跨来源按 DOI 精确去重；无 DOI 时把标题归一化（小写、去标点、压空格），
   相似度 ≥ 0.9 视为同一篇。
2. 用 `ZoteroArchive.py check` 或 `search` 查 Zotero 是否已有：
   ```sh
   python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" search --q "<DOI或标题>"
   ```
   结果表标注“已在库”/“已有 PDF”。
3. 每篇补齐：标题、作者、年份、期刊/会议、引用数、来源、访问状态
   （OA / DUT 可访问 / 需登录 / 未确认）、Zotero 状态。
4. 默认只展示前 10 篇；用户要更多再翻页或分批。
5. **结果表直接发普通消息**，利用聊天里的 Markdown 渲染；不要放进
   `question` 弹窗。表格至少包含：

   | # | 标题 | 作者 | 年份 | 期刊/会议 | 引用 | 来源 | 访问 | Zotero |
   |---|---|---|---|---|---|---|---|---|
   | 1 | [Multi-GPU SPH …](https://doi.org/…) | Chen et al. | 2024 | Ocean Engineering | 12 | Scholar | OA | 新 |

   - 标题做成链接；没有 DOI 时用出版社/arXiv 页面。
   - `#` 是后续选择用的编号，必须在整轮对话里保持稳定。
   - 超过 10 篇时先发前 10 篇，并说明“还有 N 篇，回复 `more` 查看”。

### 4. 第一次选择：让用户选要下载的文献

**先发送上一步的结果表**，确认它已经作为普通消息出现在聊天里。然后
用 `question` 只收集编号，不在弹窗里重复论文信息：

```text
question({
  questions: [{
    question: "请选择要下载的文献编号（可多选）。",
    header: "选择文献",
    multiple: true,
    options: [
      { label: "1", description: "Chen 2024 · OA" },
      { label: "2", description: "Morikawa 2026 · DUT" },
      { label: "全部下载", description: "下载上表全部 N 篇" }
    ]
  }]
})
```

规则：

- `question` 的正文和选项只放短纯文本；**不要放 Markdown 表格、链接、
  代码块、摘要**，弹窗不渲染 Markdown。
- 选项标签只用编号或 `编号 · 第一作者 年份`；描述只写短状态。
- 表格里的标题、作者、期刊、引用、访问状态以聊天里的结果表为准；
  弹窗只负责收集编号。
- 用户直接在聊天里回复编号（如 `1,3,5`、`all`）时，按文字处理，
  不要再弹一次。
- 如果用户明确说“不要弹窗”或“直接回复编号”，就不调用 `question`，
  直接发一句“请回复编号”即可。
- 超过 10 篇就分两轮，或先只给前 10 篇。
- 用户选“全部下载”就下载全部；只选部分就只下载选中的。
- 用户改口/补充条件时，重新确认一次，不要猜。

### 5. 下载到 `/tmp/GetPaper/<批次>/`

#### 5.1 启动本机接收器

```sh
python3 "$SKILL_DIR/Scripts/PdfSink.py" \
  --dir "$RUN_DIR" --state "$RUN_DIR/sink.json" --idle-seconds 900
```

用后台方式启动（shell 的 background），然后读 `$RUN_DIR/sink.json` 拿
`port` 和 `token`。接收器只监听 `127.0.0.1`，浏览器把 PDF 原始字节
POST 到：

```text
http://127.0.0.1:<port>/<token>/<文件名>.pdf
```

它会校验 `%PDF-` 和 `%%EOF`，合格才写成 `.pdf`；不合格写成 `.bin` 并记
`sink.log`。

#### 5.2 在页面内取 PDF（通用模板）

在文章页/PDF 标签页里执行（`world: "main"`）：

```js
async () => {
  const pdfUrl = "PDF_URL";
  const sink = "SINK_URL";
  const resp = await fetch(pdfUrl, { credentials: "include" });
  const ct = resp.headers.get("content-type") || "";
  const buf = await resp.arrayBuffer();
  const head = new TextDecoder().decode(buf.slice(0, 5));
  if (!head.startsWith("%PDF")) {
    return { ok: false, ct, len: buf.byteLength, finalUrl: resp.url };
  }
  await fetch(sink, {
    method: "POST",
    mode: "no-cors",
    body: buf,
    headers: { "Content-Type": "text/plain" }
  });
  return { ok: true, ct, len: buf.byteLength, finalUrl: resp.url };
}
```

- 同源 URL（文章页与 PDF 同主机）直接 `fetch`。
- 跨域 URL：先把标签页导航到 PDF URL，等 PDF 查看器打开，再
  `fetch(location.href, {credentials:"include"})`。PDF 查看器页面里
  `document.contentType === "application/pdf"` 时就可以取。
- 返回 `ok: false` 且 `ct` 是 `text/html`：如果是登录页/付费墙，标记
  `needs_login`/`paywalled`；如果是验证码/机器人检测，立即按“反爬与机器人
  检测”停止并通知用户，不要重试循环。
- 返回 `ok: true` 后，用 `sink.log` 和 `ls -l "$RUN_DIR"` 确认文件存在，
  且大小与 `len` 一致。

#### 5.3 各来源的下载路径

**ScienceDirect（DUT 机构访问，已实测）**

1. 打开文章页 `https://www.sciencedirect.com/science/article/pii/<PII>`。
2. 取 PDF 链接：
   ```js
   () => [...document.querySelectorAll('a[href*="/pdfft"]')][0]?.href || null
   ```
3. 导航到该链接，`waitUntil: "commit"`；然后**等 8–12 秒**：
   ```text
   browse_navigate({ tab, url: pdfLink, waitUntil: "commit" })
   browse_wait_for({ tab, ms: 10000, selector: "body" })
   ```
   ScienceDirect 会先过一个 `crasolve` 挑战，再跳到
   `pdf.sciencedirectassets.com` 的签名 PDF URL。
4. 检查：
   ```js
   () => ({ ct: document.contentType, url: location.href })
   ```
   `ct === "application/pdf"` 就执行 5.2 的 fetch，`pdfUrl` 用
   `location.href`。签名 URL 有效期约 300 秒，拿到后立刻取。
5. `crasolve` 正常会自动通过；如果出现验证码、`Verify you are human`、
   Cloudflare 拦截或其他机器人检测，立即按“反爬与机器人检测”停止并通知
   用户，不要重试。若只是普通登录/付费墙页，标记 `needs_login`/
   `paywalled`，不要当 PDF 入库。

**Web of Science（已实测）**

1. 打开 `https://www.webofscience.com/wos/woscc/advanced-search`。
2. 如果出现导览弹窗，点 `role=button[name="Close this tour"]`。
3. 在 `role=textbox[name="Query Preview"]` 填入
   `TS=("smoothed particle hydrodynamics" AND GPU)` 这类查询，点
   `role=button[name="Search"]`。
4. 等 `app-record` 出现，解析：
   ```js
   () => [...document.querySelectorAll('app-record')].slice(0, 10).map(rec => {
     const titleA = rec.querySelector('a[href*="/full-record/"]');
     const authors = [...rec.querySelectorAll('a[href*="/wos/author/record/"]')]
       .map(a => a.innerText.trim());
     const full = rec.querySelector('a[href*="api/gateway"]')?.href || null;
     const cited = rec.querySelector('a[href*="cited-references-summary"]')?.innerText.trim();
     const text = rec.innerText.replace(/\s+/g, " ");
     const year = (text.match(/\b(19|20)\d{2}\b/) || [])[0] || "";
     return {
       title: titleA?.innerText.trim() || "",
       record: titleA?.href || "",
       authors, year, citations: cited, fullText: full,
       snippet: text.slice(0, 260)
     };
   })
   ```
5. 全文：`fullText` 是 DUT 的 OpenURL 链接（`api/gateway?...`），在新标签页打开，
   走到出版社页面，再用“通用出版社 PDF”流程。没有 `fullText` 时用 DOI
   去 `doi.org` 或 `ZoteroArchive.py meta` 的 `landingCandidates`。
6. WoS 摘要页的标题链接是 `/wos/woscc/full-record/WOS:...`，可以打开拿 DOI、
   作者、摘要和“Full Text”按钮。

**Google Scholar**

1. 打开检索 URL，解析 `.gs_ri`：
   ```js
   () => [...document.querySelectorAll('.gs_ri')].slice(0, 10).map(el => {
     const a = el.querySelector('h3.gs_rt a');
     const meta = el.querySelector('.gs_a')?.innerText || "";
     const pdf = el.querySelector('.gs_or_ggsm a')?.href || null;
     const cited = [...el.querySelectorAll('.gs_fl a')]
       .find(x => /Cited by/i.test(x.innerText))?.innerText || "";
     return { title: a?.innerText.trim() || "", link: a?.href || "", meta, pdf, cited };
   })
   ```
2. `pdf` 有值（[PDF]）就直接 fetch；否则打开 `link` 出版社页面，走通用流程。
3. 出现 CAPTCHA、“unusual traffic”或 Google 的机器人检测页：立即按
   “反爬与机器人检测”停止并通知用户；不要重试，也不要自动改用其他来源。

**arXiv**

1. 检索页解析 `li.arxiv-result`（见 Playbook），拿 `abs` 和 `pdf`。
2. 打开 `pdf` 或用 `https://arxiv.org/pdf/<id>`，直接 fetch。
3. arXiv 的 PDF 一般不需要机构权限。

**通用出版社页面**

在文章页执行：

```js
() => {
  const m = n => document.querySelector(`meta[name="${n}"]`)?.content || null;
  const pdfLinks = [...document.querySelectorAll('a')]
    .filter(a => /pdf|download/i.test(a.innerText) || /\.pdf(\?|$)|pdfft|getPDF/i.test(a.href))
    .map(a => ({ text: a.innerText.trim().replace(/\s+/g, " ").slice(0, 60), href: a.href }))
    .slice(0, 15);
  return {
    metaPdf: m("citation_pdf_url"),
    doi: m("citation_doi"),
    title: m("citation_title"),
    journal: m("citation_journal_title"),
    date: m("citation_publication_date"),
    pdfLinks
  };
}
```

- `metaPdf` 有值：优先 fetch；同源失败就导航过去再 fetch。
- 没有 `metaPdf`：点最像 PDF 的链接（`View PDF`、`Download PDF`、`PDF`），
  等 PDF 查看器打开后 fetch `location.href`。
- 如果链接触发浏览器下载（出现保存对话框）：不要点“保存”；关掉它，
  改用“先打开 PDF 所在主机的一个普通页面，再 fetch 绝对 PDF URL”的办法，
  或者 handoff。**不要依赖 Chrome 下载管理器**（本机开启了“下载前询问”）。
- 付费墙/登录页：`handoff` 让用户完成 DUT 登录，点 Continue 后再试一次。

**CNKI / 万方**

- CNKI 用 `https://oversea.cnki.net/...`（`kns.cnki.net` 在本机有证书错误）。
- CNKI 标题会夹零宽字符，解析后清理：
  ```js
  const clean = s => s.replace(/[\u200b-\u200f\u2060-\u206f\ufeff]/g, "")
    .replace(/\s+/g, " ").trim();
  ```
- CNKI/万方下载通常要登录或有滑块验证：
  - 滑块/验证码/机器人检测：立即按“反爬与机器人检测”停止并通知用户；
    用户同意手动处理后，再
    `handoff("请拖动滑块完成验证，然后点 Continue。", tab)`。
  - 普通登录：`handoff("请用大连理工大学账号登录 CNKI/万方，然后点 Continue。", tab)`。
- 登录后仍拿不到 PDF：标记“需手动下载”，给 DOI/链接，不要绕过。

#### 5.4 失败处理

每篇记录：`downloaded` / `needs_login` / `paywalled` / `not_pdf` /
`failed`。最终报告里逐篇说明原因和下一步。不要用假 PDF、HTML 页面或
截断文件冒充成功。

如果本机接收器被 CSP 拦住（fetch 报 `TypeError: Failed to fetch`，但页面
自身能打开 PDF），用 `References/SearchPlaybook.md` 里的“base64 分块回传”
兜底。

### 6. 生成 Zotero 归档建议

下载完成后，先看库再提建议：

```sh
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" tree --samples 2
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" suggest --meta "$RUN_DIR/meta-1.json"
```

- `tree` 给完整分类路径、key、条目数、每个分类 2 个样例标题。
- `suggest` 用标题/摘要/标签给候选分类打分，输出前 5 个。
- **不要只看分数**：打开前 2–3 个候选分类的样例标题，确认主题一致。
- 论文/会议 → `Research/Fields/...`；书/教程/手册 → `Learn/...`；
  不确定就放进问题让用户选。不要默认塞 `Temp`。
- 现有分类都不合适时，建议在最近的父分类下新建一个分类，并在 `question`
  里说明；用户同意后用：
  ```sh
  python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" create-collection \
    --name "<新分类名>" --parent "<父分类路径或Key>"
  ```
  测试用的分类用 `delete-collection --key <Key>` 清理。
- 每篇给 3–5 个标签；优先复用库里已有标签（`ZoteroArchive.py tags`），
  避免 `GPU`/`gpu` 两套。
- 同一批论文可能分到不同分类，不要为了省事全塞一个。

### 7. 第二次确认：归档位置

**先在普通消息里展示归档建议表**（Markdown 在聊天里渲染）：

| # | 论文 | 建议分类 | 标签 | 理由 |
|---|---|---|---|---|
| 1 | Multi-GPU SPH … | Research/Fields/SPH/Technique/GPU/Multi-GPU | SPH, GPU, multi-GPU | 该分类已有 8 篇同类 |
| 2 | … | … | … | … |
| 3 | 已在库（4CDICFUK） | 建议跳过 | — | 已有 PDF，可补挂 |

然后用 `question` 只问动作，不重复表格：

```text
question({
  questions: [{
    question: "归档建议见上表，请选择下一步。",
    header: "归档确认",
    multiple: false,
    options: [
      { label: "同意全部", description: "按上表创建条目/补挂/跳过" },
      { label: "逐篇调整", description: "你指定编号和新分类" },
      { label: "先不归档", description: "PDF 留在 /tmp/GetPaper 批次目录" }
    ]
  }]
})
```

- `question` 里不要放分类路径表格、链接或长理由；这些都在上一条普通消息里。
- 用户选“逐篇调整”时，再问一次具体编号/分类；不要自作主张。
- 用户选“先不归档”就停，报告 PDF 路径。
- 用户可能只同意部分；按用户说的做。

### 8. 写入 Zotero

对每篇已批准的论文：

```sh
# 1) 取元数据（Crossref + OpenAlex）
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" meta \
  --doi "<DOI>" --out "$RUN_DIR/meta-1.json"

# 2) 查重
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" check \
  --meta "$RUN_DIR/meta-1.json" --json

# 3) 建条目 + 上传 PDF + 验证
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" archive \
  --meta "$RUN_DIR/meta-1.json" --pdf "$RUN_DIR/<file>.pdf" \
  --collection "Research/Fields/SPH/Technique/GPU/Multi-GPU" \
  --tags "SPH,GPU,multi-GPU" --json
```

规则：

- `check` 有重复且已有 PDF：默认跳过，不重复入库。
- 有重复但没有 PDF：问用户是否“补挂 PDF”，然后用：
  ```sh
  python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" attach \
    --item <已有条目Key> --pdf "$RUN_DIR/<file>.pdf" --json
  ```
- `archive` 返回 `created: true` 才表示新建；`attachment` 的
  `verification.fileExists` 必须为 `true`。
- 元数据缺失（Crossref/OpenAlex 都没有）时，按
  `References/SearchPlaybook.md` 的模板手写 `meta.json`，不要编造 DOI/作者。
- 写完后 `item` 和 `children` 各验证一次：
  ```sh
  python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" item --key <ItemKey>
  python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" children --key <ItemKey>
  ```
- 输出 `zotero://select/library/items/<ItemKey>` 给用户。

### 9. 交付与清理

报告：

- 检索来源和查询词
- 候选数、下载成功/失败逐篇清单
- 每篇 PDF 路径
- Zotero 条目 key、分类路径、标签、附件 key
- 失败原因和下一步（登录/手动下载/换来源）

清理：

```sh
# 关闭本次标签页（用 group 或逐个 tab）
# 停掉接收器
kill "$(python3 -c "import json; print(json.load(open('$RUN_DIR/sink.json'))['pid'])")"
```

**不要删除 `$RUN_DIR` 里的 PDF**，用户要求留在 `/tmp`。

## `question` 使用纪律

- 下载前必须确认一次（选文献）；归档前必须确认一次（选分类）。
- **长信息先发普通消息**：论文结果表、归档建议表、失败清单等必须用普通
  回复展示，利用聊天里的 Markdown 渲染。
- `question` 弹窗不渲染 Markdown：正文和选项里不要放表格、链接、代码块、
  多行 Markdown；只放一句纯文本和短标签。
- 选项标签用编号或 `编号 · 第一作者 年份`，描述用短纯文本；详细信息放在
  上一条普通消息里。
- 用户直接在聊天里回复编号或决定时，按用户的文字执行，不要再弹一次。
- 用户选择与建议不一致时，以用户为准；不要争辩。

## 硬性规则

- 不绕过付费墙，不使用 Sci-Hub；只用 OA 或浏览器里已合法登录的 DUT 订阅。
- 不把学校账号、密码、cookie 写进文件、日志、笔记或 skill。
- 不伪造 DOI、作者、年份、期刊、页码、摘要。
- 不直接改 `zotero.sqlite`；只用本地 API。
- 不把 HTML/验证码页/截断文件当成 PDF 入库。
- 遇到机器人检测/验证码/挑战页：立即停止并通知用户；不重试、不绕过、
  不自动换来源。
- 不静默跳过用户选中的论文；失败要逐篇报告。
- 不在用户没确认前写入 Zotero。
- 不重复入库；先查重，再决定新建/补挂/跳过。
- 一次只处理用户选中的篇目，不擅自扩大范围。

## 支持文件

- `Scripts/PdfSink.py`：本机 PDF 接收器（127.0.0.1、随机 token、
  `%PDF`/`%%EOF` 校验、JSONL 日志）。
- `Scripts/ZoteroArchive.py`：分类树、标签、查重、Crossref/OpenAlex 元数据、
  建条目、三步上传附件、验证、删除。
- `References/SearchPlaybook.md`：各来源的检索/解析代码、出版社 PDF 决策树、
  base64 分块兜底、元数据手写模板。
- `References/ZoteroLocalApi.md`：本地 API 端点、授权、文件上传三步协议、
  字段映射、删除版本头。
- `References/ArchivePolicy.md`：分类选择、标签、查重、`question` 模板和示例。

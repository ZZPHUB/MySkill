# 检索与下载 Playbook

本文件是 `GetPaper/SKILL.md` 的细节补充：各来源的检索、解析、PDF 定位和
失败兜底。站点改版时优先用 `snapshot` 适配，不要死守选择器。

## 1. 来源选择

| 查询情况 | 建议来源 |
|---|---|
| 英文主题，第一次找 | Google Scholar + ScienceDirect + arXiv |
| 要高质量/综述/引用分析 | 加 Web of Science |
| 中文主题/中文文献 | CNKI + 万方 + Google Scholar |
| 用户点名某个库 | 以用户为准 |

一次不要打开超过 4 个来源；每个来源最多翻 1–2 页。检索之间留几秒，
不要连续刷新。

## 2. Google Scholar

### 2.1 URL

```text
https://scholar.google.com/scholar?hl=en&as_sdt=0%2C5&q=<urlencoded query>&as_ylo=<year>&as_yhi=<year>
```

- `as_ylo`/`as_yhi` 是年份范围，可省略。
- 第 2 页加 `&start=10`。

### 2.2 解析（已实测）

```js
() => [...document.querySelectorAll('.gs_ri')].slice(0, 12).map(el => {
  const a = el.querySelector('h3.gs_rt a');
  const meta = (el.querySelector('.gs_a')?.innerText || '').trim();
  const pdf = el.querySelector('.gs_or_ggsm a')?.href || null;
  const citedText = [...el.querySelectorAll('.gs_fl a')]
    .find(x => /Cited by/i.test(x.innerText))?.innerText || '';
  const cited = (citedText.match(/\d+/) || [''])[0];
  const year = (meta.match(/\b(19|20)\d{2}\b/) || [''])[0];
  return {
    title: a?.innerText.trim() || '',
    link: a?.href || '',
    meta,
    year,
    cited: cited ? Number(cited) : null,
    pdf
  };
})
```

`meta` 形如：

```text
S Long, KKL Wong, X Fan, X Guo, C Yang - Frontiers in Physics, 2023 - frontiersin.org
```

- 第一个 ` - ` 前是作者（缩写形式，仅用于展示；元数据以 Crossref 为准）。
- 年份用正则提取。
- 第二个 ` - ` 后是出版社/站点。
- `pdf` 只有结果带 `[PDF]` 时才有；没有就打开 `link` 走出版社流程。

### 2.3 CAPTCHA / 机器人检测

出现 `unusual traffic`、`#gs_captcha_f`、`Verify you are human` 或验证码：

1. **立即停止本轮找文献流程**，不要循环刷新，不要自动换来源。
2. 用普通消息通知用户：来源、URL、检测类型、当前进度。
3. 等用户决定；用户同意手动处理后，再
   `handoff(tab, "请在页面完成 Google 验证，然后点 Continue。")`。
4. 验证完成后只重试当前页一次；仍失败就停下等用户指示。

## 3. arXiv

### 3.1 URL

```text
https://arxiv.org/search/?query=<urlencoded>&searchtype=all&abstracts=show&order=-announced_date_first&size=50
```

### 3.2 解析（已实测）

```js
() => [...document.querySelectorAll('li.arxiv-result')].slice(0, 12).map(li => ({
  title: li.querySelector('p.title')?.innerText.trim() || '',
  authors: li.querySelector('p.authors')?.innerText.trim() || '',
  abstract: (li.querySelector('p.abstract')?.innerText.trim() || '').slice(0, 300),
  submitted: li.querySelector('p.is-size-7')?.innerText.trim() || '',
  abs: li.querySelector('p.list-title a')?.href || '',
  pdf: li.querySelector('a[href*="/pdf/"]')?.href || ''
}))
```

- `pdf` 一般形如 `https://arxiv.org/pdf/2612.04351`。
- arXiv PDF 无需机构权限，直接 fetch。
- DOI 用 `10.48550/arXiv.<id>`；`ZoteroArchive.py meta` 会识别并建成
  `preprint`，`repository=arXiv`。

## 4. ScienceDirect（DUT 机构访问）

### 4.1 检索

```text
https://www.sciencedirect.com/search?qs=<urlencoded>
```

解析结果（已实测）：

```js
() => {
  const seen = new Set();
  return [...document.querySelectorAll('a[href*="/science/article/pii/"]')]
    .filter(a => {
      const m = a.href.match(/pii\/([A-Z0-9]+)/);
      if (!m || seen.has(m[1]) || /pdfft/.test(a.href)) return false;
      seen.add(m[1]);
      return true;
    })
    .slice(0, 12)
    .map(a => ({
      title: (a.innerText || '').trim().replace(/\s+/g, ' '),
      link: a.href,
      pii: (a.href.match(/pii\/([A-Z0-9]+)/) || [])[1] || ''
    }));
}
```

页面顶部出现 `Brought to you by: Dalian University of Technology` 表示机构
访问生效。

### 4.2 PDF 下载（已实测）

1. 打开文章页。
2. 取 `pdfft` 链接：

```js
() => [...document.querySelectorAll('a[href*="/pdfft"]')][0]?.href || null
```

3. 导航到该链接，然后等待 8–12 秒：

```text
browse_navigate({ tab, url: pdfLink, waitUntil: "commit" })
browse_wait_for({ tab, ms: 10000, selector: "body" })
```

4. 检查：

```js
() => ({ ct: document.contentType, url: location.href })
```

- `ct === "application/pdf"`：`location.href` 已经是
  `pdf.sciencedirectassets.com` 的签名 URL，立刻 fetch + POST 到 sink。
- 还是 `text/html` 且 URL 带 `crasolve`：正常挑战会自动通过，再等 5 秒；
  如果出现验证码、`Verify you are human`、Cloudflare 拦截，或 5 秒后仍停在
  挑战页，立即停止并通知用户，不要重试。
- `View PDF` 链接不存在：说明没有权限，标记 `paywalled`，不要硬试。

签名 URL 约 300 秒过期；不要在拿到后先做别的事。

## 5. Web of Science

### 5.1 打开高级检索

```text
https://www.webofscience.com/wos/woscc/advanced-search
```

- 首次会出现导览弹窗，点 `role=button[name="Close this tour"]`。
- 不需要个人登录也能检索；页头显示 `Sign In` 是正常的。

### 5.2 填查询并搜索

- `role=textbox[name="Query Preview"]` 填：
  - `TS=("smoothed particle hydrodynamics" AND GPU)`
  - `TS=(SPH AND (GPU OR CUDA))`
  - 年份：`PY=2020-2026`
- 点 `role=button[name="Search"]`。
- 等 `app-record` 出现（约 8–10 秒）。

### 5.3 解析（已实测）

```js
() => [...document.querySelectorAll('app-record')].slice(0, 10).map(rec => {
  const titleA = rec.querySelector('a[href*="/full-record/"]');
  const authors = [...rec.querySelectorAll('a[href*="/wos/author/record/"]')]
    .map(a => a.innerText.trim());
  const full = rec.querySelector('a[href*="api/gateway"]')?.href || null;
  const cited = rec.querySelector('a[href*="cited-references-summary"]')?.innerText.trim();
  const text = rec.innerText.replace(/\s+/g, ' ');
  const year = (text.match(/\b(19|20)\d{2}\b/) || [])[0] || '';
  const doi = (text.match(/10\.\d{4,9}\/[^\s"<>]+/) || [])[0] || '';
  return {
    title: titleA?.innerText.trim() || '',
    record: titleA?.href || '',
    authors,
    year,
    doi,
    citations: cited,
    fullText: full,
    snippet: text.slice(0, 280)
  };
})
```

- `fullText` 是 DUT 的 OpenURL 链接（`webofscience.com/api/gateway?...`），
  在新标签页打开会走学校 OpenURL 到出版社。
- `record` 是 WoS 摘要页；里面通常有 DOI、摘要和 “Full Text” 按钮。
- WoS 本身不存 PDF；最终 PDF 还是从出版社/arXiv 取。

## 6. CNKI（oversea）

### 6.1 URL

```text
https://oversea.cnki.net/kns8s/defaultresult/index?kw=<urlencoded>
```

本机 `https://kns.cnki.net` 会出现证书名错误；优先用 `oversea.cnki.net`。
如果用户明确要走校内 CNKI，先 handoff 让用户自己打开并登录。

### 6.2 解析

CNKI 会在标题里插入零宽/格式字符干扰抓取，解析后必须清理：

```js
() => {
  const clean = s => s.replace(/[\u200b-\u200f\u2060-\u206f\ufeff]/g, '')
    .replace(/\s+/g, ' ').trim();
  const links = [...document.querySelectorAll('a[href*="/kcms2/article/abstract"]')]
    .slice(0, 15)
    .map(a => ({ title: clean(a.innerText), link: a.href }))
    .filter(x => x.title.length >= 6);
  return { url: location.href, title: clean(document.title), links };
}
```

- 结果页左侧有 “Academic Journals / Theses & Dissertations” 等类型计数。
- 摘要页里找 “Download” / “PDF下载” 按钮；未登录会跳登录。
- 下载通常需要 DUT 登录或机构漫游：用 `handoff`，不要尝试绕过。
- 如果出现验证码、滑块或机器人检测，按“反爬与机器人检测”先停止并通知
  用户，不要自动重试。

## 7. 万方

```text
https://s.wanfangdata.com.cn/paper?q=<urlencoded>
```

本机常见情况：跳转到 `/verify?ip=...`，要求拖动滑块。

- 滑块/验证码/机器人检测：立即停止并通知用户；用户同意手动处理后，再
  `handoff(tab, "请拖动滑块完成万方验证，然后点 Continue。")`。
- 验证后重新导航到检索 URL。
- 下载同样可能需要登录；按 CNKI 的规则处理。

## 8. 通用出版社页面

### 8.1 读 meta 和 PDF 链接

```js
() => {
  const m = n => document.querySelector(`meta[name="${n}"]`)?.content || null;
  const pdfLinks = [...document.querySelectorAll('a')]
    .filter(a => /pdf|download/i.test(a.innerText) || /\.pdf(\?|$)|pdfft|getPDF/i.test(a.href))
    .map(a => ({ text: (a.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60), href: a.href }))
    .slice(0, 15);
  return {
    metaPdf: m('citation_pdf_url'),
    doi: m('citation_doi'),
    title: m('citation_title'),
    journal: m('citation_journal_title'),
    date: m('citation_publication_date'),
    authors: [...document.querySelectorAll('meta[name="citation_author"]')].map(x => x.content),
    pdfLinks,
    url: location.href
  };
}
```

### 8.2 决策树

1. `metaPdf` 存在：
   - 与当前页同源 → 直接 fetch。
   - 不同源 → 新标签页导航到 `metaPdf`；如果打开 PDF 查看器，
     `fetch(location.href)`；如果是 HTML 登录页，handoff。
2. 没有 `metaPdf`：
   - 点最像 PDF 的链接（`View PDF` / `Download PDF` / `PDF`）。
   - 同标签打开 → 等 PDF 查看器，fetch `location.href`。
   - 新标签打开 → 用新标签，fetch `location.href`。
3. 链接直接触发下载/保存对话框：
   - 不要尝试自动点“保存”。
   - 先试“打开 PDF 所在主机的任意普通页面，再 fetch 绝对 PDF URL”。
   - 仍不行 → handoff，让用户手动保存到 `$RUN_DIR`，然后继续归档。
4. 页面出现 `Access through your institution` / `Get Access` / `Purchase PDF`：
   - handoff 让用户完成 DUT 登录/机构认证。
   - 登录后重试一次；仍不行标记 `paywalled`。

### 8.3 目标文件名

统一用 ASCII 安全名，避免 URL 编码问题：

```text
<FirstAuthorLastName><Year>-<ShortTitle>.pdf
例：Chen2024-MultiGPU-SPH.pdf
```

去掉空格和标点，长度 ≤ 80 字符；中文作者用拼音或 `Author` 占位。
Zotero 附件的 `filename` 可以用原名，不要求和 `/tmp` 文件名一致。

## 9. 兜底：base64 分块回传（CSP 拦住 localhost 时）

如果页面 CSP 的 `connect-src` 不允许 `http://127.0.0.1`，fetch 会报
`TypeError: Failed to fetch`。此时不要放弃，用 `browse execute` 的
`files.write` 把 PDF 分块带出来（已实测 2.2MB / 33 块）：

1. 在页面里 fetch PDF，把 base64 存到 `window.__psPdf`：

```js
async () => {
  const r = await fetch('PDF_URL', { credentials: 'include' });
  const b = await r.arrayBuffer();
  const u8 = new Uint8Array(b);
  let s = '';
  const chunk = 0x8000;
  for (let i = 0; i < u8.length; i += chunk) {
    s += String.fromCharCode.apply(null, u8.subarray(i, i + chunk));
  }
  window.__psPdf = { b64: btoa(s), len: u8.length, ct: r.headers.get('content-type') };
  return { len: u8.length, ct: window.__psPdf.ct };
}
```

2. 用 `browse execute --tab <tab>`，每次取 90000 字符，累加后
   `files.write("paper.pdf.b64", b64)`：

```js
const meta = await page.evaluate(() => ({ n: window.__psPdf.b64.length }));
const parts = [];
const SIZE = 90000;
for (let i = 0; i < meta.n; i += SIZE) {
  parts.push(await page.evaluate(([a, b]) => window.__psPdf.b64.slice(a, b),
    [i, Math.min(i + SIZE, meta.n)]));
}
const written = files.write('paper.pdf.b64', parts.join(''));
return { chars: parts.join('').length, written, dir: files.dir };
```

3. 在 shell 里解码：

```sh
base64 -d -i <files.dir>/paper.pdf.b64 -o "$RUN_DIR/paper.pdf"
file "$RUN_DIR/paper.pdf"
```

限制：每次 `page.evaluate` 结果约 10 万字符；大文件会慢，但可靠。
`files.dir` 是 relay 的临时目录，通常可以直接从 shell 读。

## 10. 元数据

优先用脚本，不要手抄：

```sh
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" meta --doi "<DOI>" --out "$RUN_DIR/meta-1.json"
python3 "$SKILL_DIR/Scripts/ZoteroArchive.py" meta --title "<标题>" --out "$RUN_DIR/meta-1.json"
```

输出结构：

```json
{
  "item": {
    "itemType": "journalArticle",
    "title": "...",
    "creators": [{"creatorType": "author", "firstName": "...", "lastName": "..."}],
    "abstractNote": "...",
    "date": "2024-05",
    "publicationTitle": "...",
    "volume": "...",
    "issue": "...",
    "pages": "...",
    "DOI": "...",
    "url": "...",
    "language": "en"
  },
  "context": {
    "doi": "...",
    "pdfCandidates": ["https://.../paper.pdf"],
    "landingCandidates": ["https://doi.org/..."],
    "citationCount": 12,
    "warnings": []
  }
}
```

- `pdfCandidates` 是直接 PDF；`landingCandidates` 是文章页/DOI 页。
- 如果 Crossref/OpenAlex 都没有，按下面模板手写；缺失字段就留空/省略，
  **不要编造**：

```json
{
  "item": {
    "itemType": "journalArticle",
    "title": "从页面 citation_title 读取",
    "creators": [{"creatorType": "author", "firstName": "…", "lastName": "…"}],
    "date": "2024",
    "publicationTitle": "从 citation_journal_title 读取",
    "DOI": "从 citation_doi 读取",
    "url": "文章页 URL",
    "abstractNote": "页面摘要（可选）",
    "language": "en"
  },
  "context": {
    "doi": "…",
    "title": "…",
    "pdfCandidates": [],
    "landingCandidates": ["文章页 URL"]
  }
}
```

## 11. 常见失败与处理

| 现象 | 原因 | 处理 |
|---|---|---|
| fetch 返回 `text/html` | 登录页/付费墙/挑战页 | 登录/付费墙标记；验证码/机器人页立即停止并通知 |
| `TypeError: Failed to fetch` | CSP 拦 localhost | 用第 9 节 base64 兜底 |
| ScienceDirect 一直 `crasolve` | 挑战未过 | 验证码/拦截则立即停止并通知；普通挑战再等 5 秒 |
| 点 PDF 弹出保存对话框 | Chrome 下载前询问 | 不用下载管理器；改 fetch 或 handoff |
| PDF 只有 1 页/很小 | 预览版或截断 | 检查 `sink.log` 的字节数；重新取 |
| Scholar 429/CAPTCHA | 请求过快/机器人检测 | 立即停止并通知；不自动换来源 |
| CNKI 证书错误 | 本机代理/域名问题 | 用 `oversea.cnki.net` |
| 万方滑块 | 机器人检测 | 立即停止并通知；用户同意后再 handoff |
| WoS 导览弹窗挡住 | 首次访问 | 点 Close this tour |
| Zotero 401 | 授权未给/单次 key 用完 | 重新 `authorize`，让用户点 Always Allow |
| Zotero 412 | Server ID 变了 | 脚本会自动刷新；再失败就重启 Zotero |

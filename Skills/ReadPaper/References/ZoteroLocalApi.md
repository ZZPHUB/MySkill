# Zotero Local API 参考

## 配置文件

`Scripts/ZoteroNote.py setup` 会把本地 API 凭证保存到：

```text
~/.config/opencode/ZoteroLocalApi.json
```

字段使用大驼峰：

```json
{
  "Root": "http://127.0.0.1:23119/api",
  "ServerId": "<Zotero-Server-ID>",
  "ApiKey": "<local-api-key>",
  "AppName": "OpenCode"
}
```

文件权限固定为 `600`。不要把 `ApiKey` 写进笔记、日志或 skill 文件。

## 启动条件

1. Zotero 正在运行。
2. Zotero → 设置 → 高级 → 勾选
   “Allow other applications on this computer to communicate with Zotero”。
3. 首次运行：

```sh
python3 Scripts/ZoteroNote.py setup
```

Zotero 会弹出授权窗口，选择 **Always Allow**。

## 鉴权

- GET 请求不需要 key。
- 写请求（POST / PATCH / DELETE）需要：
  - `Zotero-API-Key: <local-api-key>`
  - `Zotero-Server-ID: <Zotero-Server-ID>`
- 缺少 `Zotero-Server-ID` 会返回 `428`；Server ID 不匹配会返回 `412`。

## 常用端点

| 操作 | 方法与路径 |
|---|---|
| 读取 Server ID | `GET /api/`，响应头 `Zotero-Server-ID` |
| 本地授权 | `POST /api/local/authorize`，body `{"appName": "OpenCode"}` |
| 搜索条目 | `GET /api/users/0/items?q=<Query>&limit=<N>` |
| 读取条目 | `GET /api/users/0/items/<ItemKey>` |
| 读取子项 | `GET /api/users/0/items/<ItemKey>/children` |
| 创建条目/笔记 | `POST /api/users/0/items`，body 为数组 |
| 更新笔记 | `PATCH /api/users/0/items/<NoteKey>` |
| 读取笔记 | `GET /api/users/0/items/<NoteKey>` |

## 创建子笔记

```json
[
  {
    "itemType": "note",
    "parentItem": "<ParentItemKey>",
    "note": "<h1>...</h1><p>...</p>",
    "tags": [
      { "tag": "gpu" },
      { "tag": "note" }
    ]
  }
]
```

`note` 字段是 HTML。Zotero 笔记支持的基础标签：

`h1`–`h3`、`p`、`ul`/`ol`/`li`、`strong`/`em`、`blockquote`、
`table`/`tr`/`th`/`td`、`code`/`pre`、`a`。

不要用 `<script>`、外部 CSS、iframe；不要依赖 MathJax。

## 更新笔记（append-index）

`append-index` 先 GET 笔记，拿到 `version`，再用 PATCH 写回：

```http
PATCH /api/users/0/items/<NoteKey>
If-Unmodified-Since-Version: <Version>
Content-Type: application/json

{"note": "<更新后的完整 HTML>"}
```

如果版本冲突（Zotero 中刚编辑过），重新 GET 后再合并。

## PDF 深链

```text
zotero://open-pdf/library/items/<AttachmentKey>?page=<PdfPageIndex>
```

- 必须是 PDF 附件的 key，不是论文条目的 key。
- `page` 是 **PDF 页索引**（从 1 开始），不是期刊印刷页码。
- 如果 PDF 有封面或前言，PDF 页索引可能比印刷页码大 1–2 页；链接用 PDF 页索引。
- 笔记里显示时可以写 `p. N`，但 N 必须与链接里的 `page` 一致。

## 读取附件路径

`find` 命令会输出：

```text
PDF_ATTACHMENT  <AttachmentKey>
PDF_FILENAME    <FileName>
PDF_PATH        <DataDir>/storage/<AttachmentKey>/<FileName>
PDF_LINK_PATTERN zotero://open-pdf/library/items/<AttachmentKey>?page=<Page>
```

数据目录的查找顺序：

1. 环境变量 `ZOTERO_DATA_DIR`
2. `~/Zotero`
3. `~/Workspace/App/zotero/DataBase`
4. macOS `prefs.js` 中的 `extensions.zotero.dataDir`

## 硬性规则

- 不直接改 `zotero.sqlite`；只用 Local API。
- 不把 API key 写进笔记、日志或 skill 文件。
- 不伪造页码、DOI、作者、实验数字。
- 没有 PDF 时明确标注“仅元数据/摘要级笔记”。
- 不绕过出版社限制下载闭源 PDF。

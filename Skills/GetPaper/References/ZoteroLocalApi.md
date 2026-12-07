# Zotero Local API 参考（GetPaper）

Zotero 10 的本地 API 是 Web API v3 的本地实现，支持条目写入、附件创建和
三步文件上传。GetPaper 只通过它读写，不碰 `zotero.sqlite`。

## 1. 配置

凭证文件：

```text
~/.config/opencode/ZoteroLocalApi.json
```

```json
{
  "Root": "http://127.0.0.1:23119/api",
  "ServerId": "<Zotero-Server-ID>",
  "ApiKey": "<local-api-key>",
  "AppName": "OpenCode"
}
```

- 文件权限必须 `600`。
- `ApiKey` 是 Zotero 10 的本地写入 key，不是 zotero.org 的 Web API key。
- 不要把 key 写进笔记、日志、meta.json 或 skill 文件。

## 2. 启动条件

1. Zotero 桌面端正在运行。
2. 设置 → 高级 → 勾选
   “Allow other applications on this computer to communicate with Zotero”。
3. 首次写入：

```sh
python3 Scripts/ZoteroArchive.py authorize
```

Zotero 弹出授权窗口，选择 **Allow** 还是 **Always Allow**：

- `Always Allow` 的 key 可长期复用，推荐。
- 只点 `Allow` 的 key 是一次性的，下一次写入会再弹窗。
- 用户点 Deny 返回 403。

## 3. 请求头

读请求不需要 key，但建议都带：

```http
Zotero-API-Version: 3
Zotero-Server-ID: <ServerId>
```

写请求必须带：

```http
Zotero-API-Version: 3
Zotero-Server-ID: <ServerId>
Zotero-API-Key: <ApiKey>
Content-Type: application/json
```

常见错误：

| 状态 | 含义 |
|---|---|
| 401 | 没有 key / key 无效 → 重新 authorize |
| 403 | 用户拒绝授权 |
| 412 | Server ID 不匹配 → 刷新 Server ID |
| 428 | 缺少 `Zotero-Server-ID`，或删除/更新缺 `If-Unmodified-Since-Version` |
| 429 | 授权弹窗太频繁/上传未完成太多 → 等 `Retry-After` |

## 4. 常用端点

| 操作 | 方法与路径 |
|---|---|
| 读 Server ID | `GET /api/`，响应头 `Zotero-Server-ID` |
| 申请写入 key | `POST /api/local/authorize`，body `{"appName":"..."}` |
| 分类列表 | `GET /api/users/0/collections?limit=1000` |
| 分类内条目 | `GET /api/users/0/collections/<Key>/items/top?limit=N` |
| 搜索条目 | `GET /api/users/0/items?q=<Query>&limit=N` |
| 读取条目 | `GET /api/users/0/items/<ItemKey>` |
| 读取子项 | `GET /api/users/0/items/<ItemKey>/children` |
| 创建条目/附件 | `POST /api/users/0/items`，body 为数组 |
| 删除条目 | `DELETE /api/users/0/items/<ItemKey>` |
| 永久删除 | `DELETE /api/users/0/items/<ItemKey>?permanent=1` |
| 附件本地路径 | `GET /api/users/0/items/<AttachmentKey>/file/view/url` |
| 上传授权 | `POST /api/users/0/items/<AttachmentKey>/file` |
| 注册上传 | 同上，body `upload=<uploadKey>` |

本地 API 默认不分页，`limit` 仍可用。

## 5. 创建论文条目

```http
POST /api/users/0/items
Content-Type: application/json

[
  {
    "itemType": "journalArticle",
    "title": "…",
    "creators": [
      {"creatorType": "author", "firstName": "Daniel", "lastName": "Morikawa"}
    ],
    "abstractNote": "…",
    "date": "2026-05",
    "publicationTitle": "Computer Methods in Applied Mechanics and Engineering",
    "volume": "…",
    "issue": "…",
    "pages": "…",
    "DOI": "10.1016/j.cma.2026.118842",
    "url": "https://doi.org/10.1016/j.cma.2026.118842",
    "language": "en",
    "collections": ["RYAQC4PR"],
    "tags": [{"tag": "SPH"}, {"tag": "GPU"}]
  }
]
```

响应：

```json
{
  "successful": {"0": {"key": "ABCD2345", "version": 1}},
  "failed": {}
}
```

- `itemType` 必须是 Zotero 支持的类型：`journalArticle`、`conferencePaper`、
  `preprint`、`book`、`bookSection`、`thesis`、`report` 等。
- `collections` 是分类 key 数组，不是路径。
- `tags` 是 `[{"tag": "..."}]`，不是字符串数组。
- 空字段可以省略；不要传未知字段，容易 400。
- `creators` 里机构作者用 `{"creatorType":"author","name":"..."}`。
- `preprint` 用 `repository` + `archiveID`（如 `arXiv:1706.03762`）。

## 6. 创建附件条目

先创建 `imported_file` 子附件，再上传文件：

```http
POST /api/users/0/items
Content-Type: application/json

[
  {
    "itemType": "attachment",
    "parentItem": "ABCD2345",
    "linkMode": "imported_file",
    "title": "Full Text PDF",
    "filename": "paper.pdf",
    "contentType": "application/pdf",
    "tags": [],
    "relations": {}
  }
]
```

响应给附件 key，例如 `EFGH6789`。

## 7. 三步文件上传

### 7.1 上传授权

```http
POST /api/users/0/items/EFGH6789/file
Content-Type: application/x-www-form-urlencoded
If-None-Match: *

md5=<md5>&filename=<name.pdf>&filesize=<bytes>&mtime=<milliseconds>
```

- `mtime` 必须是**毫秒**，不是秒。
- 新附件用 `If-None-Match: *`；替换已有文件用 `If-Match: <旧md5>`。
- 成功返回两种之一：

```json
{
  "url": "http://127.0.0.1:23119/api/local/uploads/<UploadKey>",
  "contentType": "application/pdf",
  "prefix": "",
  "suffix": "",
  "uploadKey": "<UploadKey>"
}
```

```json
{ "exists": 1 }
```

`exists: 1` 表示同 MD5 文件已在服务器上并已关联，不需要再传。

### 7.2 上传内容

本地 API 的 `prefix`/`suffix` 是空字符串，直接 POST 原始字节：

```http
POST <url>
Content-Type: <contentType 或 application/pdf>

<文件原始字节>
```

成功返回 `201 Created`。

如果返回 400/415，改为 multipart（Web API 的通用格式）：

```text
Content-Type: multipart/form-data; boundary=...
--boundary
Content-Disposition: form-data; name="upload"; filename="paper.pdf"
Content-Type: application/pdf

<文件字节>
--boundary--
```

（本地 API 文档给的是“POST the file contents to url”，优先原始字节。）

### 7.3 注册上传

```http
POST /api/users/0/items/EFGH6789/file
Content-Type: application/x-www-form-urlencoded
If-None-Match: *

upload=<UploadKey>
```

成功返回 `204 No Content`，附件条目会更新 `filename`/`md5`/`mtime`。

## 8. 验证附件

`GET /api/users/0/items/<AttachmentKey>` 的 `links.enclosure`：

```json
{
  "href": "file:///Users/zzp/Workspace/App/zotero/DataBase/storage/EFGH6789/paper.pdf",
  "type": "application/pdf",
  "title": "paper.pdf",
  "length": 14581798
}
```

`ZoteroArchive.py` 会 URL 解码、检查文件存在和大小。必须满足：

- `links.enclosure.href` 以 `file://` 开头
- 文件存在
- 文件大小与上传字节数一致

`/file/view/url` 也返回纯文本的 `file://` URL，可作为备用校验。

## 9. 删除（清理测试条目）

Zotero 10 的 DELETE 需要版本头：

```http
DELETE /api/users/0/items/<ItemKey>?permanent=1
If-Unmodified-Since-Version: <version>
```

- 先 `GET` 条目拿 `version`。
- 再 DELETE；`?permanent=1` 直接永久删除。
- 缺少版本头会返回 `428`。
- 删除父条目会一起删除子附件和 storage 目录。

`ZoteroArchive.py delete --key <Key> --permanent` 已处理版本头。

## 10. 查重

`ZoteroArchive.py check --meta meta.json` 会：

1. 用 DOI 做 `q=` 搜索。
2. 用标题前 16 个词做 `q=` 搜索。
3. DOI 精确匹配 → 相似度 1.0；否则用标题 token/CJK bigram Jaccard。
4. 相似度 ≥ 0.72 列为候选，≥ 0.86 视为重复。
5. 对候选查 `children`，标记 `hasPdf`。

`archive` 默认遇到重复就退出（exit 2），让 agent 问用户：

- 已有 PDF → 跳过。
- 没有 PDF → `attach --item <Key> --pdf <Path>` 补挂。
- 用户坚持新建 → `archive --force`。

## 11. 字段映射（Crossref/OpenAlex → Zotero）

| Crossref/OpenAlex | Zotero |
|---|---|
| `title` | `title` |
| `author.given/family` | `creators[].firstName/lastName` |
| `author.name` | `creators[].name` |
| `issued.date-parts` | `date`（`YYYY` / `YYYY-MM` / `YYYY-MM-DD`） |
| `container-title` | `publicationTitle` / `proceedingsTitle` |
| `volume` / `issue` / `page` | `volume` / `issue` / `pages` |
| `publisher` | `publisher` / `university` / `institution` |
| `ISSN` / `ISBN` | `ISSN` / `ISBN` |
| `abstract`（JATS） | `abstractNote`（去标签） |
| `language` | `language`（`en`/`zh`/…） |
| `DOI` | `DOI` |
| `URL` | `url` |
| `type=journal-article` | `journalArticle` |
| `type=proceedings-article` | `conferencePaper` |
| `type=posted-content` / arXiv DOI | `preprint` |
| `type=book-chapter` | `bookSection` |
| `type=book/monograph` | `book` |
| `type=dissertation` | `thesis` |
| `type=report` | `report` |

注意：

- DOI 大小写不敏感，但 Zotero 里保留原始写法更规范（`10.48550/arXiv.…`）。
- arXiv DOI：`10.48550/arXiv.<id>` → `preprint` + `repository=arXiv` +
  `archiveID=arXiv:<id>`。
- 中文标题/摘要 → `language=zh`。
- 不要传 `relations: {}` 给条目创建（脚本会去掉）；附件模板可以保留空对象。

## 12. 安全与边界

- 只写本地 Zotero，不把 key 发到任何远程服务。
- 不直接改 `zotero.sqlite`。
- 不上传用户没有合法访问权的 PDF。
- 不伪造元数据。
- 测试新流程时用 `Temp` 分类，完成后 `delete --permanent` 清理。

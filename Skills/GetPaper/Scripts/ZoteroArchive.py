#!/usr/bin/env python3
"""ZoteroArchive - GetPaper's Zotero helper.

Uses the Zotero desktop local API (Zotero 10+) for reads and writes, including
the three-step attachment upload.  No external Python packages are required.

Typical use:

    python3 ZoteroArchive.py tree --samples 2
    python3 ZoteroArchive.py meta --doi 10.1016/j.oceaneng.2024.116854 --out meta.json
    python3 ZoteroArchive.py suggest --meta meta.json
    python3 ZoteroArchive.py archive --meta meta.json --pdf /tmp/GetPaper/x/a.pdf \
        --collection "Research/Fields/SPH/Technique/GPU" --tags "SPH,GPU"

All commands print JSON with --json; human-readable text otherwise.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import html as html_lib
import json
import math
import os
import re
import secrets
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG_PATH = Path.home() / ".config/opencode/ZoteroLocalApi.json"
DEFAULT_ROOT = "http://127.0.0.1:23119/api"
APP_NAME = "OpenCode GetPaper"
USER_AGENT = "GetPaper/1.0"

COMMON_FIELDS = {
    "itemType",
    "title",
    "creators",
    "abstractNote",
    "date",
    "language",
    "DOI",
    "url",
    "shortTitle",
    "rights",
    "extra",
    "collections",
    "tags",
    "relations",
    "archive",
    "archiveLocation",
    "libraryCatalog",
    "callNumber",
}

TYPE_FIELDS = {
    "journalArticle": {
        "publicationTitle",
        "volume",
        "issue",
        "pages",
        "ISSN",
        "journalAbbreviation",
        "series",
        "seriesTitle",
        "seriesText",
    },
    "conferencePaper": {
        "proceedingsTitle",
        "conferenceName",
        "place",
        "publisher",
        "pages",
        "ISBN",
    },
    "preprint": {"repository", "archiveID", "place", "DOI"},
    "book": {
        "publisher",
        "place",
        "ISBN",
        "edition",
        "series",
        "seriesNumber",
        "numPages",
        "numberOfVolumes",
    },
    "bookSection": {
        "bookTitle",
        "publisher",
        "place",
        "pages",
        "ISBN",
        "edition",
        "series",
        "seriesNumber",
    },
    "thesis": {"university", "thesisType", "place", "numPages"},
    "report": {"institution", "reportType", "reportNumber", "place", "pages"},
}

CROSSREF_TYPES = {
    "journal-article": "journalArticle",
    "proceedings-article": "conferencePaper",
    "posted-content": "preprint",
    "book-chapter": "bookSection",
    "book": "book",
    "monograph": "book",
    "edited-book": "book",
    "reference-book": "book",
    "report": "report",
    "dissertation": "thesis",
}

OPENALEX_TYPES = {
    "article": "journalArticle",
    "review": "journalArticle",
    "letter": "journalArticle",
    "editorial": "journalArticle",
    "erratum": "journalArticle",
    "conference-paper": "conferencePaper",
    "proceedings-article": "conferencePaper",
    "preprint": "preprint",
    "book-chapter": "bookSection",
    "book": "book",
    "dissertation": "thesis",
    "report": "report",
}

STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "using",
    "based",
    "study",
    "analysis",
    "method",
    "methods",
    "numerical",
    "simulation",
    "simulations",
    "model",
    "modeling",
    "modelling",
    "research",
    "paper",
    "article",
    "review",
    "new",
    "novel",
    "improved",
    "towards",
    "toward",
    "via",
    "under",
    "over",
    "between",
    "its",
    "their",
    "this",
    "that",
    "these",
    "those",
    "part",
    "effects",
    "effect",
    "application",
    "applications",
    "approach",
    "approaches",
    "framework",
    "high",
    "order",
    "large",
    "scale",
}


class ZoteroError(RuntimeError):
    pass


def eprint(*args: object) -> None:
    print(*args, file=sys.stderr, flush=True)


def read_json(path: Path | str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path | str, data: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def header_value(headers: dict, name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


class HttpResult:
    def __init__(self, status: int, headers: dict, body: bytes):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self) -> object:
        if not self.body:
            return None
        try:
            return json.loads(self.body.decode("utf-8"))
        except json.JSONDecodeError:
            return None

    def text(self) -> str:
        return self.body.decode("utf-8", "replace")


def http(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    body: bytes | None = None,
    timeout: int = 60,
) -> HttpResult:
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", USER_AGENT)
    for key, value in (headers or {}).items():
        if value is not None:
            req.add_header(key, str(value))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return HttpResult(resp.status, dict(resp.headers), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResult(exc.code, dict(exc.headers), exc.read())
    except urllib.error.URLError as exc:
        raise ZoteroError(f"Cannot reach {url}: {exc}") from exc


def clean_text(value: object) -> str:
    if not value:
        return ""
    text = html_lib.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def first(value: object) -> str:
    if isinstance(value, list):
        for item in value:
            if item:
                return str(item)
        return ""
    return str(value or "")


def normalize_doi(value: object) -> str:
    text = str(value or "").strip()
    text = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", text, flags=re.I)
    return text.strip().lower()


def norm_title(value: object) -> str:
    text = clean_text(value).lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def cjk_bigrams(text: str) -> set[str]:
    chars = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", text)
    if len(chars) < 2:
        return {chars} if chars else set()
    return {chars[i : i + 2] for i in range(len(chars) - 1)}


def title_similarity(a: object, b: object) -> float:
    na, nb = norm_title(a), norm_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.95 * min(len(na), len(nb)) / max(len(na), len(nb))
    ta, tb = set(na.split()), set(nb.split())
    token_score = len(ta & tb) / max(1, len(ta | tb))
    ga, gb = cjk_bigrams(na), cjk_bigrams(nb)
    gram_score = len(ga & gb) / max(1, len(ga | gb))
    # Token Jaccard ignores word order ("Attention Is All You Need" vs
    # "Is Attention All You Need?"); the sequence ratio keeps them apart.
    sequence_score = difflib.SequenceMatcher(None, na, nb).ratio()
    return max(sequence_score, 0.85 * token_score, 0.85 * gram_score)


def looks_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def crossref_date(message: dict) -> str:
    for key in ("issued", "published-print", "published-online", "published", "created"):
        parts = ((message.get(key) or {}).get("date-parts") or [[]])[0]
        if parts and parts[0]:
            if len(parts) == 1:
                return f"{int(parts[0]):04d}"
            if len(parts) == 2:
                return f"{int(parts[0]):04d}-{int(parts[1]):02d}"
            return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return ""


def openalex_abstract(inverted: dict | None) -> str:
    if not inverted:
        return ""
    positions: dict[int, str] = {}
    for word, indexes in inverted.items():
        for index in indexes or []:
            positions[int(index)] = word
    return " ".join(positions[i] for i in sorted(positions))


class Zotero:
    def __init__(self, config_path: Path | str = CONFIG_PATH, root: str | None = None):
        self.config_path = Path(config_path)
        self.config = read_json(self.config_path) if self.config_path.exists() else {}
        self.root = (
            root
            or os.environ.get("ZOTERO_LOCAL_API_ROOT")
            or self.config.get("Root")
            or DEFAULT_ROOT
        ).rstrip("/")
        self.server_id = self.config.get("ServerId")
        self.api_key = self.config.get("ApiKey")
        self._refresh_server_id()

    def _save_config(self) -> None:
        self.config.update(
            {
                "Root": self.root,
                "ServerId": self.server_id,
                "AppName": self.config.get("AppName") or APP_NAME,
            }
        )
        if self.api_key:
            self.config["ApiKey"] = self.api_key
        write_json(self.config_path, self.config)
        try:
            os.chmod(self.config_path, 0o600)
        except OSError:
            pass

    def _refresh_server_id(self) -> None:
        result = http("GET", self.root + "/", headers={"Zotero-API-Version": "3"})
        if result.status >= 400:
            raise ZoteroError(
                f"Zotero local API is not available at {self.root} "
                f"(HTTP {result.status}). Start Zotero and enable local API."
            )
        server_id = header_value(result.headers, "Zotero-Server-ID")
        if server_id:
            self.server_id = server_id
        if self.config.get("ServerId") != self.server_id:
            self._save_config()

    def authorize(self) -> str:
        eprint(
            "Zotero is asking for write permission. "
            "Click Allow or Always Allow in the Zotero window."
        )
        body = json.dumps({"appName": APP_NAME}).encode("utf-8")
        result = http(
            "POST",
            self.root + "/local/authorize",
            headers={
                "Content-Type": "application/json",
                "Zotero-Server-ID": self.server_id or "",
                "Zotero-API-Version": "3",
            },
            body=body,
        )
        if result.status == 403:
            raise ZoteroError("Zotero write authorization was denied.")
        if result.status >= 400:
            raise ZoteroError(
                f"Zotero authorization failed (HTTP {result.status}): {result.text()[:500]}"
            )
        data = result.json() if isinstance(result.json(), dict) else {}
        key = data.get("key") if isinstance(data, dict) else None
        if not key:
            raise ZoteroError(f"Zotero authorization response had no key: {result.text()[:500]}")
        self.api_key = key
        self._save_config()
        return key

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict | None = None,
        write: bool | None = None,
        retry: bool = True,
    ) -> HttpResult:
        if write is None:
            write = method.upper() in ("POST", "PUT", "PATCH", "DELETE")
        url = path if path.startswith("http") else self.root + (path if path.startswith("/") else "/" + path)
        request_headers = {"Zotero-API-Version": "3"}
        if self.server_id:
            request_headers["Zotero-Server-ID"] = self.server_id
        if body is not None and "Content-Type" not in (headers or {}):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
                request_headers["Content-Type"] = "application/json"
        if write:
            if not self.api_key:
                self.authorize()
            request_headers["Zotero-API-Key"] = self.api_key
        request_headers.update(headers or {})
        result = http(method, url, headers=request_headers, body=body)
        if result.status == 401 and write and retry:
            self.authorize()
            return self.request(method, path, body=body, headers=headers, write=write, retry=False)
        if result.status == 412 and retry:
            self._refresh_server_id()
            return self.request(method, path, body=body, headers=headers, write=write, retry=False)
        if result.status == 429 and retry:
            retry_after = header_value(result.headers, "Retry-After") or "2"
            try:
                delay = min(float(retry_after), 30.0)
            except ValueError:
                delay = 2.0
            time.sleep(delay)
            return self.request(method, path, body=body, headers=headers, write=write, retry=False)
        return result

    def get(self, path: str, params: dict | None = None) -> object:
        if params:
            query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            path = path + ("&" if "?" in path else "?") + query
        result = self.request("GET", path)
        if result.status >= 400:
            raise ZoteroError(f"GET {path} failed (HTTP {result.status}): {result.text()[:500]}")
        return result.json()

    def write(self, method: str, path: str, payload: object | None = None, headers: dict | None = None) -> HttpResult:
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json", **(headers or {})}
        result = self.request(method, path, body=body, headers=headers, write=True)
        if result.status >= 400:
            raise ZoteroError(
                f"{method} {path} failed (HTTP {result.status}): {result.text()[:800]}"
            )
        return result


def build_tree(zotero: Zotero) -> list[dict]:
    collections = zotero.get("/users/0/collections", {"limit": 1000}) or []
    by_key = {item["key"]: item for item in collections}

    def path_of(item: dict) -> str:
        parts: list[str] = []
        current = item
        seen: set[str] = set()
        while current and current["key"] not in seen:
            seen.add(current["key"])
            parts.append(current.get("data", {}).get("name", ""))
            parent_key = current.get("data", {}).get("parentCollection")
            current = by_key.get(parent_key) if parent_key else None
        return "/".join(reversed([p for p in parts if p]))

    result = []
    for item in collections:
        result.append(
            {
                "key": item["key"],
                "path": path_of(item),
                "numItems": item.get("meta", {}).get("numItems", 0),
                "numCollections": item.get("meta", {}).get("numCollections", 0),
            }
        )
    result.sort(key=lambda row: row["path"].lower())
    return result


def collection_samples(zotero: Zotero, key: str, count: int) -> list[dict]:
    items = zotero.get(f"/users/0/collections/{key}/items/top", {"limit": max(count * 3, 6)}) or []
    samples = []
    for item in items:
        data = item.get("data", {})
        if data.get("itemType") in ("attachment", "note"):
            continue
        samples.append(
            {
                "title": data.get("title", ""),
                "date": data.get("date", ""),
                "itemType": data.get("itemType", ""),
            }
        )
        if len(samples) >= count:
            break
    return samples


def resolve_collection(zotero: Zotero, ref: str, tree: list[dict] | None = None) -> str:
    ref = (ref or "").strip()
    if re.fullmatch(r"[A-Z0-9]{8}", ref):
        return ref
    tree = tree or build_tree(zotero)
    normalized = ref.replace("\\", "/").strip("/").lower()
    exact = [row for row in tree if row["path"].lower() == normalized]
    if len(exact) == 1:
        return exact[0]["key"]
    suffix = [row for row in tree if row["path"].lower().endswith("/" + normalized)]
    if len(suffix) == 1:
        return suffix[0]["key"]
    partial = [row for row in tree if normalized in row["path"].lower()]
    if len(partial) == 1:
        return partial[0]["key"]
    names = ", ".join(row["path"] for row in (exact or suffix or partial)[:6])
    raise ZoteroError(f"Collection '{ref}' did not resolve to exactly one collection. Matches: {names or 'none'}")


def existing_tags(zotero: Zotero) -> dict[str, str]:
    tags = zotero.get("/users/0/tags", {"limit": 1000}) or []
    result = {}
    for tag in tags:
        name = tag.get("tag", "")
        if name:
            result.setdefault(name.lower(), name)
    return result


def resolve_tags(zotero: Zotero, raw: str | None, extra: list[str] | None = None) -> list[str]:
    values: list[str] = []
    if raw:
        values.extend(re.split(r"[,;，；]+", raw))
    values.extend(extra or [])
    known = existing_tags(zotero)
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = clean_text(value)
        if not tag:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(known.get(key, tag))
        if len(result) >= 8:
            break
    return result


def zotero_fields_for(item_type: str) -> set[str]:
    return COMMON_FIELDS | TYPE_FIELDS.get(item_type, set())


def clean_item(item: dict) -> dict:
    item_type = item.get("itemType") or "journalArticle"
    allowed = zotero_fields_for(item_type)
    result: dict = {}
    for key, value in item.items():
        if key in allowed and value not in (None, "", [], {}):
            result[key] = value
    result["itemType"] = item_type
    result["title"] = clean_text(result.get("title")) or "Untitled"
    creators = []
    for creator in result.get("creators") or []:
        if not isinstance(creator, dict):
            continue
        creator_type = creator.get("creatorType") or "author"
        if creator.get("name"):
            creators.append({"creatorType": creator_type, "name": clean_text(creator["name"])})
        elif creator.get("lastName") or creator.get("firstName"):
            creators.append(
                {
                    "creatorType": creator_type,
                    "firstName": clean_text(creator.get("firstName", "")),
                    "lastName": clean_text(creator.get("lastName", "")),
                }
            )
    result["creators"] = creators
    tags = []
    for tag in result.get("tags") or []:
        name = tag.get("tag") if isinstance(tag, dict) else tag
        name = clean_text(name)
        if name:
            tags.append({"tag": name})
    if tags:
        result["tags"] = tags
    else:
        result.pop("tags", None)
    if result.get("collections"):
        result["collections"] = [str(key) for key in result["collections"]]
    else:
        result.pop("collections", None)
    result.pop("relations", None)
    return result


def parse_create_response(result: HttpResult) -> str:
    data = result.json()
    if isinstance(data, list):
        if data and isinstance(data[0], dict):
            key = data[0].get("key")
            if key:
                return key
        raise ZoteroError(f"Unexpected create response: {result.text()[:800]}")
    if not isinstance(data, dict):
        raise ZoteroError(f"Unexpected create response: {result.text()[:800]}")
    failed = data.get("failed") or {}
    if failed:
        raise ZoteroError(f"Zotero rejected the item: {json.dumps(failed, ensure_ascii=False)[:1200]}")
    successful = data.get("successful") or {}
    for value in successful.values():
        if isinstance(value, dict) and value.get("key"):
            return value["key"]
    raise ZoteroError(f"Create response had no key: {result.text()[:800]}")


def create_item(zotero: Zotero, item: dict) -> str:
    payload = clean_item(item)
    result = zotero.write("POST", "/users/0/items", [payload])
    return parse_create_response(result)


def attachment_children(zotero: Zotero, parent_key: str) -> list[dict]:
    children = zotero.get(f"/users/0/items/{parent_key}/children", {"limit": 100}) or []
    result = []
    for child in children:
        data = child.get("data", {})
        if data.get("itemType") != "attachment":
            continue
        result.append(
            {
                "key": child["key"],
                "title": data.get("title", ""),
                "contentType": data.get("contentType", ""),
                "linkMode": data.get("linkMode", ""),
                "filename": data.get("filename", ""),
            }
        )
    return result


def has_pdf(zotero: Zotero, parent_key: str) -> bool:
    return any(
        child.get("contentType") == "application/pdf"
        or child.get("filename", "").lower().endswith(".pdf")
        for child in attachment_children(zotero, parent_key)
    )


def find_duplicates(zotero: Zotero, meta: dict, limit: int = 25) -> list[dict]:
    item = meta.get("item", meta)
    doi = normalize_doi(item.get("DOI") or meta.get("context", {}).get("doi"))
    title = item.get("title") or ""
    candidates: dict[str, dict] = {}
    if doi:
        for candidate in zotero.get("/users/0/items", {"q": doi, "limit": limit}) or []:
            candidates[candidate["key"]] = candidate
    if title:
        query = " ".join(norm_title(title).split()[:16]) or title
        for candidate in zotero.get("/users/0/items", {"q": query, "limit": limit}) or []:
            candidates[candidate["key"]] = candidate
    results = []
    for candidate in candidates.values():
        data = candidate.get("data", {})
        if data.get("itemType") in ("attachment", "note"):
            continue
        candidate_doi = normalize_doi(data.get("DOI"))
        if doi and candidate_doi == doi:
            score = 1.0
        else:
            score = title_similarity(title, data.get("title", ""))
        if score < 0.72:
            continue
        results.append(
            {
                "key": candidate["key"],
                "title": data.get("title", ""),
                "DOI": data.get("DOI", ""),
                "itemType": data.get("itemType", ""),
                "collections": data.get("collections", []),
                "similarity": round(score, 3),
                "hasPdf": has_pdf(zotero, candidate["key"]),
            }
        )
    results.sort(key=lambda row: row["similarity"], reverse=True)
    return results


def upload_attachment_file(zotero: Zotero, attachment_key: str, pdf_path: Path) -> dict:
    data = pdf_path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ZoteroError(f"{pdf_path} is not a PDF file")
    md5 = hashlib.md5(data).hexdigest()
    stat = pdf_path.stat()
    params = {
        "md5": md5,
        "filename": pdf_path.name,
        "filesize": len(data),
        "mtime": int(stat.st_mtime * 1000),
    }
    body = urllib.parse.urlencode(params).encode("utf-8")
    authorization = zotero.request(
        "POST",
        f"/users/0/items/{attachment_key}/file",
        body=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "If-None-Match": "*",
        },
    )
    if authorization.status >= 400:
        raise ZoteroError(
            f"Upload authorization failed (HTTP {authorization.status}): {authorization.text()[:800]}"
        )
    upload = authorization.json() or {}
    if not isinstance(upload, dict):
        raise ZoteroError(f"Unexpected upload authorization: {authorization.text()[:800]}")
    if upload.get("exists"):
        return {"exists": True, "md5": md5}

    upload_url = upload.get("url")
    upload_key = upload.get("uploadKey")
    if not upload_url or not upload_key:
        raise ZoteroError(f"Upload authorization missing url/uploadKey: {upload}")
    upload_url = urllib.parse.urljoin(zotero.root + "/", upload_url)

    prefix = upload.get("prefix") or ""
    suffix = upload.get("suffix") or ""
    content_type = upload.get("contentType") or "application/pdf"
    upload_body = prefix.encode("utf-8") + data + suffix.encode("utf-8")
    upload_result = http(
        "POST",
        upload_url,
        headers={"Content-Type": content_type},
        body=upload_body,
    )
    if upload_result.status >= 400:
        # Local Zotero normally accepts the raw body above; fall back to the
        # multipart form used by the Web API if a future version expects it.
        boundary = "----GetPaper" + secrets.token_hex(12)
        parts: list[bytes] = []
        for field, value in (("prefix", prefix), ("suffix", suffix)):
            if value:
                parts.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode(
                        "utf-8"
                    )
                )
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="upload"; '
                f'filename="{pdf_path.name}"\r\nContent-Type: application/pdf\r\n\r\n'
            ).encode("utf-8")
        )
        multipart_body = b"".join(parts) + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
        upload_result = http(
            "POST",
            upload_url,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            body=multipart_body,
        )
    if upload_result.status >= 400:
        raise ZoteroError(
            f"File upload failed (HTTP {upload_result.status}): {upload_result.text()[:800]}"
        )

    register_body = urllib.parse.urlencode({"upload": upload_key}).encode("utf-8")
    register = zotero.request(
        "POST",
        f"/users/0/items/{attachment_key}/file",
        body=register_body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "If-None-Match": "*",
        },
    )
    if register.status >= 400:
        raise ZoteroError(
            f"Upload registration failed (HTTP {register.status}): {register.text()[:800]}"
        )
    return {"exists": False, "md5": md5, "uploadStatus": upload_result.status, "registerStatus": register.status}


def verify_attachment(zotero: Zotero, attachment_key: str) -> dict:
    item = zotero.get(f"/users/0/items/{attachment_key}") or {}
    enclosure = ((item.get("links") or {}).get("enclosure") or {})
    file_url = enclosure.get("href") or ""
    file_path = ""
    file_exists = False
    file_size = None
    if file_url.startswith("file://"):
        file_path = urllib.parse.unquote(urllib.parse.urlparse(file_url).path)
        file_exists = os.path.exists(file_path)
        if file_exists:
            file_size = os.path.getsize(file_path)
    return {
        "key": attachment_key,
        "fileUrl": file_url,
        "filePath": file_path,
        "fileExists": file_exists,
        "fileSize": file_size,
        "itemTitle": (item.get("data") or {}).get("title", ""),
        "filename": (item.get("data") or {}).get("filename", ""),
    }


def create_attachment(zotero: Zotero, parent_key: str, pdf_path: Path, title: str) -> str:
    attachment = {
        "itemType": "attachment",
        "parentItem": parent_key,
        "linkMode": "imported_file",
        "title": title or "Full Text PDF",
        "filename": pdf_path.name,
        "contentType": "application/pdf",
        "tags": [],
        "relations": {},
    }
    result = zotero.write("POST", "/users/0/items", [attachment])
    attachment_key = parse_create_response(result)
    try:
        upload_result = upload_attachment_file(zotero, attachment_key, pdf_path)
    except Exception:
        try:
            zotero.request("DELETE", f"/users/0/items/{attachment_key}")
        except Exception:
            pass
        raise
    verification = verify_attachment(zotero, attachment_key)
    if not verification.get("fileExists"):
        eprint(f"Warning: attachment {attachment_key} was created but its file was not verified.")
    return attachment_key


def fetch_crossref(doi: str | None, title: str | None) -> tuple[dict | None, list[str]]:
    warnings: list[str] = []
    if doi:
        url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
        result = http("GET", url, headers={"Accept": "application/json"})
        if result.status == 200:
            data = result.json() or {}
            if isinstance(data, dict) and data.get("message"):
                return data["message"], warnings
            warnings.append("Crossref returned an unexpected payload.")
        elif result.status == 404:
            warnings.append(f"Crossref has no record for DOI {doi}.")
        else:
            warnings.append(f"Crossref lookup failed (HTTP {result.status}).")
    if title:
        query = urllib.parse.urlencode({"query.bibliographic": title, "rows": 5})
        result = http("GET", "https://api.crossref.org/works?" + query, headers={"Accept": "application/json"})
        if result.status == 200:
            data = result.json() or {}
            items = ((data.get("message") or {}).get("items") or [])
            if items:
                items.sort(key=lambda item: title_similarity(title, first(item.get("title"))), reverse=True)
                best = items[0]
                if title_similarity(title, first(best.get("title"))) >= 0.55:
                    return best, warnings
                warnings.append("Crossref title search found no close match.")
        else:
            warnings.append(f"Crossref title search failed (HTTP {result.status}).")
    return None, warnings


def fetch_openalex(doi: str | None, title: str | None) -> tuple[dict | None, list[str]]:
    warnings: list[str] = []
    if doi:
        url = "https://api.openalex.org/works/doi:" + urllib.parse.quote(doi, safe="")
        result = http("GET", url, headers={"Accept": "application/json"})
        if result.status == 200:
            data = result.json()
            if isinstance(data, dict):
                return data, warnings
        elif result.status != 404:
            warnings.append(f"OpenAlex DOI lookup failed (HTTP {result.status}).")
    if title:
        query = urllib.parse.urlencode({"search": title, "per-page": 5})
        result = http("GET", "https://api.openalex.org/works?" + query, headers={"Accept": "application/json"})
        if result.status == 200:
            data = result.json() or {}
            results = data.get("results") or []
            if results:
                results.sort(key=lambda item: title_similarity(title, item.get("title")), reverse=True)
                best = results[0]
                if title_similarity(title, best.get("title")) >= 0.55:
                    return best, warnings
                warnings.append("OpenAlex title search found no close match.")
        else:
            warnings.append(f"OpenAlex title search failed (HTTP {result.status}).")
    return None, warnings


def openalex_authors(openalex: dict) -> list[dict]:
    creators = []
    for authorship in openalex.get("authorships") or []:
        name = clean_text((authorship.get("author") or {}).get("display_name"))
        if not name:
            continue
        if "," in name:
            last, first = [part.strip() for part in name.split(",", 1)]
            creators.append({"creatorType": "author", "firstName": first, "lastName": last})
        elif " " in name and not looks_chinese(name):
            first, last = name.rsplit(" ", 1)
            creators.append({"creatorType": "author", "firstName": first, "lastName": last})
        else:
            creators.append({"creatorType": "author", "name": name})
    return creators


def crossref_authors(message: dict) -> list[dict]:
    creators = []
    for author in message.get("author") or []:
        if author.get("family") or author.get("given"):
            creators.append(
                {
                    "creatorType": "author",
                    "firstName": clean_text(author.get("given", "")),
                    "lastName": clean_text(author.get("family", "")),
                }
            )
        elif author.get("name"):
            creators.append({"creatorType": "author", "name": clean_text(author["name"])})
    return creators


def arxiv_id(doi: str | None, url: str | None = None) -> str:
    match = re.search(r"10\.48550/arxiv\.(.+)$", doi or "", flags=re.I)
    if match:
        return match.group(1)
    match = re.search(r"arxiv\.org/(?:abs|pdf)/([^?#]+)", url or "", flags=re.I)
    if match:
        return match.group(1).removesuffix(".pdf")
    return ""


def collect_fulltext_candidates(message: dict, openalex: dict | None, doi: str) -> tuple[list[str], list[str]]:
    pdfs: list[str] = []
    landings: list[str] = []

    def add(urls: list[str], value: object) -> None:
        if not value:
            return
        url = html_lib.unescape(str(value))
        if url.startswith("http") and url not in pdfs and url not in landings:
            urls.append(url)

    if openalex:
        best = openalex.get("best_oa_location") or {}
        add(pdfs, best.get("pdf_url"))
        add(landings, best.get("landing_page_url"))
        add(landings, (openalex.get("open_access") or {}).get("oa_url"))
        for location in openalex.get("locations") or []:
            add(pdfs, location.get("pdf_url"))
            add(landings, location.get("landing_page_url"))
    for link in message.get("link") or []:
        if "pdf" in (link.get("content-type") or "").lower():
            add(pdfs, link.get("URL"))
        else:
            add(landings, link.get("URL"))
    add(landings, message.get("URL"))
    add(landings, f"https://doi.org/{doi}" if doi else None)
    arxiv = arxiv_id(doi, message.get("URL"))
    if arxiv:
        add(pdfs, f"https://arxiv.org/pdf/{arxiv}")
    return pdfs, landings


def build_meta(doi: str | None, title: str | None) -> dict:
    doi_input = (doi or "").strip()
    doi_norm = normalize_doi(doi_input) if doi_input else ""
    message, crossref_warnings = fetch_crossref(doi_norm or None, title)
    openalex, openalex_warnings = fetch_openalex(doi_norm or None, title)
    warnings = crossref_warnings + openalex_warnings
    if not message and not openalex:
        raise ZoteroError(
            "No metadata found in Crossref or OpenAlex. "
            "Pass a correct DOI or title, or build the JSON by hand from the page."
        )

    message = message or {}
    openalex = openalex or {}
    if not doi_input and title and openalex:
        openalex_doi = normalize_doi(openalex.get("doi"))
        openalex_similarity = title_similarity(title, openalex.get("title"))
        crossref_similarity = title_similarity(title, first(message.get("title")))
        if openalex_doi and openalex_similarity >= 0.95 and openalex_similarity > crossref_similarity + 0.05:
            better_message, better_crossref_warnings = fetch_crossref(openalex_doi, None)
            better_openalex, better_openalex_warnings = fetch_openalex(openalex_doi, None)
            if better_message or better_openalex:
                message = better_message or {}
                openalex = better_openalex or openalex
                warnings.extend(better_crossref_warnings + better_openalex_warnings)
    doi = doi_input or clean_text(message.get("DOI")) or clean_text(openalex.get("doi"))
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi, flags=re.I).strip()
    arxiv_doi = re.match(r"10\.48550/arxiv\.(.+)$", doi, flags=re.I)
    if arxiv_doi:
        doi = f"10.48550/arXiv.{arxiv_doi.group(1)}"
    doi_norm = normalize_doi(doi)
    arxiv = arxiv_id(doi_norm, clean_text(message.get("URL")) or clean_text(openalex.get("id")))

    crossref_type = message.get("type", "")
    item_type = CROSSREF_TYPES.get(crossref_type, "")
    if not item_type:
        source_type = ((openalex.get("primary_location") or {}).get("source") or {}).get("type")
        item_type = OPENALEX_TYPES.get(str(openalex.get("type") or ""), "")
        if not item_type:
            item_type = "conferencePaper" if source_type == "conference" else "journalArticle"
            warnings.append(f"Unknown type '{crossref_type or openalex.get('type')}', defaulted to {item_type}.")
    if arxiv:
        item_type = "preprint"

    raw_title = first(message.get("title")) or clean_text(openalex.get("title")) or title or ""
    if title and raw_title:
        match_score = title_similarity(title, raw_title)
        if match_score < 0.95:
            warnings.append(
                f"Requested title differs from matched title (similarity={match_score:.2f}); "
                "verify the DOI/title before archiving."
            )
    creators = crossref_authors(message) or openalex_authors(openalex)
    if not creators:
        warnings.append("No authors found; add creators manually if needed.")

    publication = first(message.get("container-title")) or clean_text(
        ((openalex.get("primary_location") or {}).get("source") or {}).get("display_name")
    )
    date = crossref_date(message) or str(openalex.get("publication_date") or openalex.get("publication_year") or "")
    abstract = clean_text(message.get("abstract")) or openalex_abstract(openalex.get("abstract_inverted_index"))
    language = clean_text(message.get("language")) or clean_text(openalex.get("language"))
    if not language:
        language = "zh" if looks_chinese(raw_title) else "en"
    language = language.split("-")[0].lower()

    biblio = openalex.get("biblio") or {}
    pages = clean_text(message.get("page"))
    if not pages and biblio.get("first_page"):
        pages = str(biblio.get("first_page"))
        if biblio.get("last_page"):
            pages += "-" + str(biblio.get("last_page"))

    issn = first(message.get("ISSN"))
    isbn = first(message.get("ISBN"))
    url = clean_text(message.get("URL")) or (f"https://doi.org/{doi}" if doi else "") or clean_text(openalex.get("id"))

    item: dict = {
        "itemType": item_type,
        "title": clean_text(raw_title),
        "creators": creators,
        "abstractNote": abstract,
        "date": date,
        "language": language,
        "DOI": doi,
        "url": url,
    }

    if item_type == "journalArticle":
        item.update(
            {
                "publicationTitle": publication,
                "volume": clean_text(message.get("volume") or biblio.get("volume")),
                "issue": clean_text(message.get("issue") or biblio.get("issue")),
                "pages": pages,
                "ISSN": issn,
            }
        )
    elif item_type == "conferencePaper":
        item.update(
            {
                "proceedingsTitle": publication,
                "conferenceName": clean_text((message.get("event") or {}).get("name")),
                "place": clean_text((message.get("event") or {}).get("location")),
                "publisher": clean_text(message.get("publisher")),
                "pages": pages,
                "ISBN": isbn,
            }
        )
    elif item_type == "preprint":
        item.update(
            {
                "repository": "arXiv" if arxiv else (publication or "Preprint"),
                "archiveID": f"arXiv:{arxiv}" if arxiv else "",
                "place": "",
            }
        )
        if arxiv:
            item["url"] = f"https://arxiv.org/abs/{arxiv}"
    elif item_type == "bookSection":
        item.update(
            {
                "bookTitle": publication,
                "publisher": clean_text(message.get("publisher")),
                "place": clean_text((message.get("publisher-location") or "")),
                "pages": pages,
                "ISBN": isbn,
            }
        )
    elif item_type == "book":
        item.update(
            {
                "publisher": clean_text(message.get("publisher")),
                "place": clean_text(message.get("publisher-location")),
                "ISBN": isbn,
                "numPages": str(message.get("page-count") or ""),
            }
        )
    elif item_type == "thesis":
        item.update(
            {
                "university": clean_text(message.get("publisher")) or publication,
                "thesisType": clean_text(message.get("type")),
                "place": clean_text(message.get("publisher-location")),
            }
        )
    elif item_type == "report":
        item.update(
            {
                "institution": clean_text(message.get("publisher")) or publication,
                "reportType": clean_text(message.get("type")),
                "reportNumber": clean_text(message.get("number")),
                "place": clean_text(message.get("publisher-location")),
            }
        )

    pdf_candidates, landing_candidates = collect_fulltext_candidates(message, openalex, doi)
    context = {
        "doi": doi,
        "title": item["title"],
        "crossrefType": crossref_type,
        "openalexType": openalex.get("type"),
        "citationCount": openalex.get("cited_by_count"),
        "openAccess": openalex.get("open_access") or {},
        "pdfCandidates": pdf_candidates,
        "landingCandidates": landing_candidates,
        "sources": [name for name, value in (("crossref", message), ("openalex", openalex)) if value],
        "warnings": warnings,
    }
    return {"item": item, "context": context}


def item_payload_from_meta(meta: dict) -> dict:
    if isinstance(meta.get("item"), dict):
        return meta["item"]
    return meta


def cmd_tree(zotero: Zotero, args: argparse.Namespace) -> None:
    tree = build_tree(zotero)
    rows = []
    for row in tree:
        samples = collection_samples(zotero, row["key"], args.samples) if args.samples else []
        rows.append({**row, "samples": samples})
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        print(f"{row['path']}\t{row['key']}\titems={row['numItems']}\tsub={row['numCollections']}")
        for sample in row["samples"]:
            date = f" ({sample['date'][:4]})" if sample.get("date") else ""
            print(f"  - {sample['title'][:110]}{date}")


def cmd_tags(zotero: Zotero, args: argparse.Namespace) -> None:
    tags = zotero.get("/users/0/tags", {"limit": 1000}) or []
    rows = [
        {"tag": tag.get("tag", ""), "count": tag.get("meta", {}).get("numItems", 0)}
        for tag in tags
        if tag.get("tag")
    ]
    rows.sort(key=lambda row: (-row["count"], row["tag"].lower()))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        print(f"{row['count']}\t{row['tag']}")


def cmd_search(zotero: Zotero, args: argparse.Namespace) -> None:
    items = zotero.get("/users/0/items", {"q": args.q, "limit": args.limit}) or []
    rows = []
    for item in items:
        data = item.get("data", {})
        if data.get("itemType") in ("attachment", "note"):
            continue
        rows.append(
            {
                "key": item["key"],
                "itemType": data.get("itemType", ""),
                "title": data.get("title", ""),
                "date": data.get("date", ""),
                "DOI": data.get("DOI", ""),
                "collections": data.get("collections", []),
            }
        )
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        print(f"{row['key']}\t{row['itemType']}\t{row['date'][:10]}\t{row['title'][:100]}\t{row['DOI']}")


def cmd_check(zotero: Zotero, args: argparse.Namespace) -> None:
    meta = read_json(args.meta)
    duplicates = find_duplicates(zotero, meta)
    payload = {"duplicates": duplicates, "hasDuplicate": bool(duplicates)}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if not duplicates:
        print("NO_MATCH")
        return
    for row in duplicates:
        print(
            f"{row['key']}\tsimilarity={row['similarity']}\tpdf={row['hasPdf']}\t"
            f"{row['title'][:100]}\t{row['DOI']}"
        )


def cmd_meta(zotero: Zotero, args: argparse.Namespace) -> None:
    meta = build_meta(args.doi, args.title)
    if args.tags:
        meta["item"]["tags"] = [{"tag": tag} for tag in resolve_tags(zotero, args.tags)]
    if args.out:
        write_json(args.out, meta)
    if args.json or not args.out:
        print(json.dumps(meta, ensure_ascii=False, indent=2))
    else:
        item = meta["item"]
        print(f"Title: {item.get('title')}")
        print(f"Type:  {item.get('itemType')}")
        print(f"DOI:   {item.get('DOI')}")
        print(f"File:  {args.out}")
        for url in meta["context"].get("pdfCandidates") or []:
            print(f"PDF candidate: {url}")
        for url in (meta["context"].get("landingCandidates") or [])[:5]:
            print(f"Landing page: {url}")


def keyword_set(item: dict) -> set[str]:
    text = " ".join(
        [
            str(item.get("title") or ""),
            str(item.get("abstractNote") or ""),
            str(item.get("publicationTitle") or item.get("proceedingsTitle") or ""),
            " ".join(tag.get("tag", "") if isinstance(tag, dict) else str(tag) for tag in item.get("tags") or []),
        ]
    )
    normalized = norm_title(text)
    tokens = {token for token in normalized.split() if len(token) >= 3 and token not in STOPWORDS}
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", normalized):
        tokens.update(chunk[i : i + 2] for i in range(len(chunk) - 1))
    return tokens


def cmd_suggest(zotero: Zotero, args: argparse.Namespace) -> None:
    meta = read_json(args.meta)
    item = item_payload_from_meta(meta)
    keywords = keyword_set(item)
    tree = build_tree(zotero)
    scored = []
    for row in tree:
        path = row["path"]
        lowered = path.lower()
        path_parts = {part for part in re.split(r"[^0-9a-z\u4e00-\u9fff]+", lowered) if part}
        score = 0.0
        reasons = []
        for keyword in keywords:
            if keyword in path_parts or any(keyword == part or keyword in part for part in path_parts):
                score += 3.0
                reasons.append(keyword)
        samples = collection_samples(zotero, row["key"], 4)
        for sample in samples:
            similarity = title_similarity(item.get("title"), sample.get("title"))
            if similarity >= 0.25:
                score += similarity * 2.0
                reasons.append(f"similar:{sample.get('title', '')[:40]}")
        depth = path.count("/")
        score += depth * 0.25
        if lowered.startswith("temp"):
            score -= 4.0
        if lowered.startswith("myself") or lowered.startswith("work"):
            score -= 2.0
        if score <= 0:
            continue
        scored.append(
            {
                "path": path,
                "key": row["key"],
                "score": round(score, 2),
                "numItems": row["numItems"],
                "reasons": sorted(set(reasons))[:8],
                "samples": samples,
            }
        )
    scored.sort(key=lambda row: row["score"], reverse=True)
    scored = scored[: args.limit]
    payload = {"keywords": sorted(keywords), "candidates": scored}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print("Keywords: " + ", ".join(sorted(keywords)[:20]))
    for row in scored:
        print(f"{row['score']:>5}  {row['path']}  [{row['key']}] items={row['numItems']}")
        if row["reasons"]:
            print(f"       reasons: {', '.join(row['reasons'][:5])}")


def cmd_create(zotero: Zotero, args: argparse.Namespace) -> None:
    meta = read_json(args.meta)
    item = dict(item_payload_from_meta(meta))
    collection_key = resolve_collection(zotero, args.collection)
    item["collections"] = [collection_key]
    tags = resolve_tags(zotero, args.tags)
    if tags:
        item["tags"] = [{"tag": tag} for tag in tags]
    key = create_item(zotero, item)
    payload = {"key": key, "collection": collection_key, "title": item.get("title", ""), "tags": tags}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Created {key}\t{item.get('title', '')}\tcollection={collection_key}")


def cmd_attach(zotero: Zotero, args: argparse.Namespace) -> None:
    pdf = Path(args.pdf).expanduser().resolve()
    if not pdf.exists():
        raise ZoteroError(f"PDF not found: {pdf}")
    attachment_key = create_attachment(zotero, args.item, pdf, args.title)
    verification = verify_attachment(zotero, attachment_key)
    payload = {
        "item": args.item,
        "attachment": attachment_key,
        "title": args.title,
        **verification,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Attached {attachment_key} to {args.item}\t{pdf.name}\t{verification.get('fileSize')} bytes")


def cmd_archive(zotero: Zotero, args: argparse.Namespace) -> None:
    meta = read_json(args.meta)
    item = dict(item_payload_from_meta(meta))
    pdf = Path(args.pdf).expanduser().resolve()
    if not pdf.exists():
        raise ZoteroError(f"PDF not found: {pdf}")
    if not pdf.read_bytes().startswith(b"%PDF-"):
        raise ZoteroError(f"Not a PDF: {pdf}")

    existing_key = args.attach_to_existing
    duplicates = find_duplicates(zotero, meta)
    if duplicates and not args.force and not existing_key:
        payload = {
            "created": False,
            "duplicates": duplicates,
            "hint": "Item already exists. Re-run with --attach-to-existing <KEY> or --force.",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        raise SystemExit(2)

    if existing_key:
        parent_key = existing_key
    else:
        collection_key = resolve_collection(zotero, args.collection)
        item["collections"] = [collection_key]
        tags = resolve_tags(zotero, args.tags)
        if tags:
            item["tags"] = [{"tag": tag} for tag in tags]
        parent_key = create_item(zotero, item)

    attachments_before = {child["key"] for child in attachment_children(zotero, parent_key)}
    attachment_key = create_attachment(zotero, parent_key, pdf, args.title)
    attachments_after = {child["key"] for child in attachment_children(zotero, parent_key)}
    verification = verify_attachment(zotero, attachment_key)

    payload = {
        "created": not bool(existing_key),
        "item": parent_key,
        "attachment": attachment_key,
        "attachmentIsNew": attachment_key not in attachments_before,
        "title": item.get("title", ""),
        "pdf": str(pdf),
        "verification": verification,
        "duplicates": duplicates,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Archived {parent_key}\t{item.get('title', '')}")
        print(f"Attachment {attachment_key}\t{verification.get('filePath') or verification.get('fileUrl')}")
        if verification.get("fileSize"):
            print(f"File size {verification['fileSize']} bytes")


def cmd_item(zotero: Zotero, args: argparse.Namespace) -> None:
    item = zotero.get(f"/users/0/items/{args.key}")
    if args.json:
        print(json.dumps(item, ensure_ascii=False, indent=2))
        return
    data = (item or {}).get("data") or {}
    print(f"{args.key}\t{data.get('itemType')}\t{data.get('date', '')[:10]}\t{data.get('title', '')}")
    if data.get("DOI"):
        print(f"DOI: {data['DOI']}")
    if data.get("collections"):
        print("Collections: " + ", ".join(data["collections"]))


def cmd_children(zotero: Zotero, args: argparse.Namespace) -> None:
    children = attachment_children(zotero, args.key)
    if args.json:
        print(json.dumps(children, ensure_ascii=False, indent=2))
        return
    for child in children:
        print(f"{child['key']}\t{child['contentType']}\t{child['filename']}\t{child['title']}")


def cmd_authorize(zotero: Zotero, args: argparse.Namespace) -> None:
    key = zotero.authorize()
    print(json.dumps({"ok": True, "keyTail": key[-4:], "remembered": bool(zotero.config.get("ApiKey"))}, ensure_ascii=False))


def cmd_create_collection(zotero: Zotero, args: argparse.Namespace) -> None:
    payload: dict = {"name": args.name}
    if args.parent:
        payload["parentCollection"] = resolve_collection(zotero, args.parent)
    result = zotero.write("POST", "/users/0/collections", [payload])
    key = parse_create_response(result)
    print(
        json.dumps(
            {"key": key, "name": args.name, "parentCollection": payload.get("parentCollection")},
            ensure_ascii=False,
        )
    )


def cmd_delete_collection(zotero: Zotero, args: argparse.Namespace) -> None:
    item = zotero.get(f"/users/0/collections/{args.key}") or {}
    version = item.get("version")
    headers = {"If-Unmodified-Since-Version": str(version)} if version is not None else {}
    result = zotero.request("DELETE", f"/users/0/collections/{args.key}", headers=headers)
    if result.status >= 400:
        raise ZoteroError(f"Delete collection failed (HTTP {result.status}): {result.text()[:500]}")
    print(json.dumps({"deletedCollection": args.key}, ensure_ascii=False))


def cmd_delete(zotero: Zotero, args: argparse.Namespace) -> None:
    attempts = []
    suffix = "?permanent=1" if args.permanent else ""
    for _ in range(2):
        item = zotero.get(f"/users/0/items/{args.key}") or {}
        version = item.get("version")
        headers = {"If-Unmodified-Since-Version": str(version)} if version is not None else {}
        result = zotero.request("DELETE", f"/users/0/items/{args.key}{suffix}", headers=headers)
        attempts.append({"status": result.status, "body": result.text()[:300]})
        if result.status < 400:
            break
    if attempts and attempts[-1]["status"] >= 400:
        raise ZoteroError(f"Delete failed: {json.dumps(attempts, ensure_ascii=False)}")
    print(json.dumps({"deleted": args.key, "permanent": bool(args.permanent), "attempts": attempts}, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Zotero local API helper for GetPaper.")
    parser.add_argument("--config", default=str(CONFIG_PATH), help="Path to ZoteroLocalApi.json.")
    parser.add_argument("--root", default=None, help="Override the local API root URL.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    tree = subparsers.add_parser("tree", help="Print the collection tree.")
    tree.add_argument("--samples", type=int, default=0, help="Include N sample titles per collection.")
    tree.add_argument("--json", action="store_true")
    tree.set_defaults(func=cmd_tree)

    tags = subparsers.add_parser("tags", help="List existing tags with counts.")
    tags.add_argument("--json", action="store_true")
    tags.set_defaults(func=cmd_tags)

    search = subparsers.add_parser("search", help="Quick search existing items.")
    search.add_argument("--q", required=True)
    search.add_argument("--limit", type=int, default=25)
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_search)

    check = subparsers.add_parser("check", help="Check a metadata file against the library.")
    check.add_argument("--meta", required=True)
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=cmd_check)

    meta = subparsers.add_parser("meta", help="Build a Zotero item from Crossref/OpenAlex.")
    meta.add_argument("--doi", default=None)
    meta.add_argument("--title", default=None)
    meta.add_argument("--tags", default=None)
    meta.add_argument("--out", default=None)
    meta.add_argument("--json", action="store_true")
    meta.set_defaults(func=cmd_meta)

    suggest = subparsers.add_parser("suggest", help="Suggest collections for a metadata file.")
    suggest.add_argument("--meta", required=True)
    suggest.add_argument("--limit", type=int, default=5)
    suggest.add_argument("--json", action="store_true")
    suggest.set_defaults(func=cmd_suggest)

    create = subparsers.add_parser("create", help="Create an item in a collection.")
    create.add_argument("--meta", required=True)
    create.add_argument("--collection", required=True, help="Collection key or path.")
    create.add_argument("--tags", default=None)
    create.add_argument("--json", action="store_true")
    create.set_defaults(func=cmd_create)

    attach = subparsers.add_parser("attach", help="Attach a PDF to an existing item.")
    attach.add_argument("--item", required=True)
    attach.add_argument("--pdf", required=True)
    attach.add_argument("--title", default="Full Text PDF")
    attach.add_argument("--json", action="store_true")
    attach.set_defaults(func=cmd_attach)

    archive = subparsers.add_parser("archive", help="Create an item and upload its PDF.")
    archive.add_argument("--meta", required=True)
    archive.add_argument("--pdf", required=True)
    archive.add_argument("--collection", default=None, help="Collection key or path (omit with --attach-to-existing).")
    archive.add_argument("--tags", default=None)
    archive.add_argument("--title", default="Full Text PDF")
    archive.add_argument("--force", action="store_true", help="Create even if a duplicate is found.")
    archive.add_argument("--attach-to-existing", default=None, help="Attach the PDF to this item key instead.")
    archive.add_argument("--json", action="store_true")
    archive.set_defaults(func=cmd_archive)

    item = subparsers.add_parser("item", help="Show an item.")
    item.add_argument("--key", required=True)
    item.add_argument("--json", action="store_true")
    item.set_defaults(func=cmd_item)

    children = subparsers.add_parser("children", help="List attachment children.")
    children.add_argument("--key", required=True)
    children.add_argument("--json", action="store_true")
    children.set_defaults(func=cmd_children)

    authorize = subparsers.add_parser("authorize", help="Request a local API write key.")
    authorize.set_defaults(func=cmd_authorize)

    delete = subparsers.add_parser("delete", help="Delete an item (trash or permanent).")
    delete.add_argument("--key", required=True)
    delete.add_argument("--permanent", action="store_true")
    delete.set_defaults(func=cmd_delete)

    create_collection = subparsers.add_parser("create-collection", help="Create a collection.")
    create_collection.add_argument("--name", required=True)
    create_collection.add_argument("--parent", default=None, help="Parent collection key or path.")
    create_collection.set_defaults(func=cmd_create_collection)

    delete_collection = subparsers.add_parser("delete-collection", help="Delete a collection.")
    delete_collection.add_argument("--key", required=True)
    delete_collection.set_defaults(func=cmd_delete_collection)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        zotero = Zotero(Path(args.config), args.root)
    except ZoteroError as exc:
        eprint(str(exc))
        return 1
    try:
        args.func(zotero, args)
    except ZoteroError as exc:
        eprint(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

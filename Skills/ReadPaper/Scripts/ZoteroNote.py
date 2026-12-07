#!/usr/bin/env python3
"""Zotero Local API helper for reading papers and creating indexed reading notes.

Commands:
  setup                 Authorize this app and save a local API key.
  search --query Q      Search items by title/DOI/creator.
  find --item KEY       Show item metadata, children, and PDF attachment key.
  page-map --text FILE  Build a section-to-page map from ===== PAGE N ===== text.
  check-note ...        Validate zotero://open-pdf links and the index table.
  note --parent KEY ... Create a child note from an HTML file.
  append-index ...      Add or replace the 原文索引 table in an existing note.
  get-note --note KEY   Export a note's HTML.

No third-party dependencies. Works with Zotero 7/10's built-in Local API.

Naming convention: all project-owned variables, functions, classes and
constants use PascalCase. External API field names and HTTP headers keep
their required spelling.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ConfigPath = Path.home() / ".config/opencode/ZoteroLocalApi.json"
DefaultRoot = "http://127.0.0.1:23119/api"
DefaultApp = "OpenCode"


# ---------------------------------------------------------------------------
# Credentials and HTTP
# ---------------------------------------------------------------------------

def LoadConfig() -> dict:
    if ConfigPath.exists():
        try:
            return json.loads(ConfigPath.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def SaveConfig(Config: dict) -> None:
    ConfigPath.parent.mkdir(parents=True, exist_ok=True)
    ConfigPath.write_text(
        json.dumps(Config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.chmod(ConfigPath, stat.S_IRUSR | stat.S_IWUSR)


def Credentials() -> tuple[str, str, str]:
    Config = LoadConfig()
    Root = os.environ.get("ZOTERO_LOCAL_API_ROOT") or Config.get("Root") or DefaultRoot
    ApiKey = os.environ.get("ZOTERO_LOCAL_API_KEY") or Config.get("ApiKey") or ""
    ServerId = os.environ.get("ZOTERO_SERVER_ID") or Config.get("ServerId") or ""
    return Root.rstrip("/"), ApiKey, ServerId


def ApiRequest(
    Method: str,
    PathSuffix: str,
    Data=None,
    *,
    Root=None,
    ApiKey=None,
    ServerId=None,
    ContentType="application/json",
    ExtraHeaders=None,
    Timeout=60,
):
    Root, SavedKey, SavedServerId = Credentials()
    Root = (Root or DefaultRoot).rstrip("/")
    ApiKey = ApiKey if ApiKey is not None else SavedKey
    ServerId = ServerId if ServerId is not None else SavedServerId
    Url = Root + PathSuffix if PathSuffix.startswith("/") else Root + "/" + PathSuffix
    Headers = {"Accept": "application/json"}
    if ApiKey:
        Headers["Zotero-API-Key"] = ApiKey
    if ServerId:
        Headers["Zotero-Server-ID"] = ServerId
    if ExtraHeaders:
        Headers.update({Key: Value for Key, Value in ExtraHeaders.items() if Value is not None})
    Body = None
    if Data is not None:
        Body = json.dumps(Data, ensure_ascii=False).encode("utf-8")
        Headers["Content-Type"] = ContentType
    Request = urllib.request.Request(Url, data=Body, headers=Headers, method=Method)
    try:
        with urllib.request.urlopen(Request, timeout=Timeout) as Response:
            Raw = Response.read()
            if not Raw:
                return None
            try:
                return json.loads(Raw.decode("utf-8"))
            except json.JSONDecodeError:
                return Raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as Exc:
        Detail = Exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"HTTP {Exc.code} from {Url}\n{Detail}") from Exc
    except urllib.error.URLError as Exc:
        raise SystemExit(
            f"Cannot reach Zotero at {Root}. Is Zotero running and the Local API enabled?\n{Exc}"
        ) from Exc


def UsersPath(PathSuffix: str) -> str:
    return "/users/0" + PathSuffix


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def CmdSetup(Args) -> None:
    Root = Args.Root.rstrip("/")
    try:
        with urllib.request.urlopen(Root + "/", timeout=15) as Response:
            ServerId = Response.headers.get("Zotero-Server-ID", "")
    except Exception as Exc:
        raise SystemExit(
            f"Cannot reach Zotero Local API at {Root}. Start Zotero and enable "
            f"Settings > Advanced > 'Allow other applications on this computer to communicate with Zotero'.\n{Exc}"
        ) from Exc
    if not ServerId:
        raise SystemExit("Zotero did not return a Zotero-Server-ID header.")

    Payload = json.dumps({"appName": Args.AppName}, ensure_ascii=False).encode("utf-8")
    Request = urllib.request.Request(
        Root + "/local/authorize",
        data=Payload,
        headers={"Content-Type": "application/json", "Zotero-Server-ID": ServerId},
        method="POST",
    )
    try:
        with urllib.request.urlopen(Request, timeout=180) as Response:
            Auth = json.loads(Response.read().decode("utf-8"))
    except urllib.error.HTTPError as Exc:
        Detail = Exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Authorization failed: HTTP {Exc.code}\n{Detail}") from Exc

    ApiKey = Auth.get("key")
    if not ApiKey:
        raise SystemExit(f"Unexpected authorization response: {Auth}")
    Config = {
        "Root": Root,
        "ServerId": ServerId,
        "ApiKey": ApiKey,
        "AppName": Args.AppName,
    }
    SaveConfig(Config)
    print(f"Saved Zotero Local API credentials to {ConfigPath}")
    print(f"ServerId\t{ServerId}")
    if not Auth.get("remember"):
        print("Note: this key is single-use. Run setup again when you get a 401.")
    print("You can now use: python3 Scripts/ZoteroNote.py find --item <Key>")


# ---------------------------------------------------------------------------
# Search / find
# ---------------------------------------------------------------------------

def CmdSearch(Args) -> None:
    Query = urllib.parse.quote(Args.Query)
    Data = ApiRequest("GET", UsersPath(f"/items?q={Query}&limit={Args.Limit}"))
    Items = Data if isinstance(Data, list) else Data.get("data", [])
    if not Items:
        print("No items found.")
        return
    for Entry in Items:
        ItemData = Entry.get("data", {})
        Title = re.sub(r"\s+", " ", ItemData.get("title", "")).strip()
        print(f"{Entry.get('key')}\t{ItemData.get('itemType')}\t{Title[:110]}\t{ItemData.get('DOI', '')}")


def FindDataDir():
    Env = os.environ.get("ZOTERO_DATA_DIR")
    if Env:
        Candidate = Path(Env).expanduser()
        if (Candidate / "storage").is_dir():
            return Candidate
    Candidates = [
        Path.home() / "Zotero",
        Path.home() / "Workspace/App/zotero/DataBase",
    ]
    Profiles = Path.home() / "Library/Application Support/Zotero/Profiles"
    if Profiles.is_dir():
        for Prefs in Profiles.glob("*/prefs.js"):
            try:
                Text = Prefs.read_text(encoding="utf-8", errors="ignore")
                Match = re.search(r'extensions\.zotero\.dataDir"\s*,\s*"([^"]+)"', Text)
                if Match:
                    Candidates.insert(0, Path(Match.group(1)))
            except Exception:
                pass
    for Candidate in Candidates:
        if (Candidate / "storage").is_dir():
            return Candidate
    return None


def CmdFind(Args) -> None:
    Item = ApiRequest("GET", UsersPath(f"/items/{Args.Item}"))
    if not isinstance(Item, dict):
        raise SystemExit(f"Item not found: {Args.Item}")
    ItemData = Item.get("data", {})
    print(f"ITEM\t{Args.Item}")
    print(f"TYPE\t{ItemData.get('itemType')}")
    print(f"TITLE\t{re.sub(r'\\s+', ' ', ItemData.get('title', '')).strip()}")
    print(f"DOI\t{ItemData.get('DOI', '')}")
    print(f"DATE\t{ItemData.get('date', '')}")
    print(f"PUBLICATION\t{ItemData.get('publicationTitle', '')}")
    if ItemData.get("tags"):
        print("TAGS\t" + ", ".join(Tag.get("tag", "") for Tag in ItemData["tags"]))

    Children = ApiRequest("GET", UsersPath(f"/items/{Args.Item}/children"))
    Children = Children if isinstance(Children, list) else Children.get("data", [])
    print(f"CHILDREN\t{len(Children)}")
    DataDir = FindDataDir()
    for Child in Children:
        ChildData = Child.get("data", {})
        Key = Child.get("key")
        ContentType = ChildData.get("contentType", "")
        FileName = ChildData.get("filename", "")
        print(f"  {Key}\t{ChildData.get('itemType')}\t{ContentType}\t{FileName}")
        if ChildData.get("itemType") == "attachment" and (
            ContentType == "application/pdf" or FileName.lower().endswith(".pdf")
        ):
            print(f"PDF_ATTACHMENT\t{Key}")
            print(f"PDF_FILENAME\t{FileName}")
            if DataDir:
                PdfPath = DataDir / "storage" / Key / FileName
                if PdfPath.exists():
                    print(f"PDF_PATH\t{PdfPath}")
            print(f"PDF_LINK_PATTERN\tzotero://open-pdf/library/items/{Key}?page=<Page>")


# ---------------------------------------------------------------------------
# Page map
# ---------------------------------------------------------------------------

HeadingPattern = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+([A-Z][^\n]{2,120})$")
AppendixPattern = re.compile(r"^\s*(Appendix\s+[A-Z](?:\.\s*[A-Z][^\n]{2,120})?)\s*$")
NamedHeadings = {
    "Abstract",
    "Keywords",
    "Introduction",
    "Conclusion",
    "Conclusions",
    "References",
    "Acknowledgement",
    "Acknowledgements",
    "CRediT authorship contribution statement",
    "Data availability",
    "Declaration of competing interest",
}


def ParsePageText(Text: str) -> dict[int, str]:
    Pages = {}
    CurrentPage = None
    Lines = []
    for Line in Text.splitlines():
        Match = re.match(r"^===== PAGE (\d+) =====$", Line.strip())
        if Match:
            if CurrentPage is not None:
                Pages[CurrentPage] = "\n".join(Lines).strip()
            CurrentPage = int(Match.group(1))
            Lines = []
        elif CurrentPage is not None:
            Lines.append(Line)
    if CurrentPage is not None:
        Pages[CurrentPage] = "\n".join(Lines).strip()
    return Pages


def FindHeadings(Pages: dict[int, str]) -> list[dict]:
    Headings = []
    LastTopLevel = 0
    SeenTopLevels = set()
    for PageNumber in sorted(Pages):
        for Line in Pages[PageNumber].splitlines():
            Line = Line.strip()
            if not Line:
                continue
            Normalized = re.sub(r"\s+", "", Line).lower()
            if Normalized == "abstract":
                Headings.append(
                    {
                        "Section": "Abstract",
                        "Level": 1,
                        "Title": "Abstract",
                        "StartPage": PageNumber,
                    }
                )
                continue
            if Normalized.startswith("keywords"):
                Headings.append(
                    {
                        "Section": "Keywords",
                        "Level": 1,
                        "Title": "Keywords",
                        "StartPage": PageNumber,
                    }
                )
                continue
            Match = HeadingPattern.match(Line)
            if Match:
                Number = Match.group(1)
                Title = Match.group(2).strip()
                Level = Number.count(".") + 1
                if len(Title) <= 3 or Title.endswith("."):
                    continue
                if Level == 1 and Number.isdigit():
                    TopLevel = int(Number)
                    if TopLevel < 1 or TopLevel > LastTopLevel + 1:
                        continue
                    LastTopLevel = max(LastTopLevel, TopLevel)
                    SeenTopLevels.add(TopLevel)
                elif Level > 1:
                    TopLevel = int(Number.split(".")[0])
                    if TopLevel not in SeenTopLevels:
                        continue
                else:
                    continue
                Headings.append(
                    {
                        "Section": Number,
                        "Level": Level,
                        "Title": Title,
                        "StartPage": PageNumber,
                    }
                )
                continue
            AppendixMatch = AppendixPattern.match(Line)
            if AppendixMatch:
                AppendixText = AppendixMatch.group(1).strip()
                AppendixLabel = " ".join(AppendixText.split()[:2]).rstrip(".")
                Headings.append(
                    {
                        "Section": AppendixLabel,
                        "Level": 1,
                        "Title": AppendixText,
                        "StartPage": PageNumber,
                    }
                )
                continue
            for Named in NamedHeadings:
                if Line == Named or Line.startswith(Named + " "):
                    Headings.append(
                        {
                            "Section": Named,
                            "Level": 1,
                            "Title": Line,
                            "StartPage": PageNumber,
                        }
                    )
                    break

    Seen = set()
    Unique = []
    for Heading in Headings:
        Key = (Heading["Section"], Heading["Title"], Heading["StartPage"])
        if Key in Seen:
            continue
        Seen.add(Key)
        Unique.append(Heading)

    for Index, Heading in enumerate(Unique):
        if Index + 1 < len(Unique):
            NextStart = Unique[Index + 1]["StartPage"]
            Heading["EndPage"] = NextStart if NextStart == Heading["StartPage"] else NextStart - 1
        else:
            Heading["EndPage"] = max(Pages) if Pages else Heading["StartPage"]
    return Unique


def CmdPageMap(Args) -> None:
    TextPath = Path(Args.Text).expanduser()
    if not TextPath.exists():
        raise SystemExit(f"Text file not found: {TextPath}")
    Text = TextPath.read_text(encoding="utf-8")
    Pages = ParsePageText(Text)
    Headings = FindHeadings(Pages)
    if Args.Format == "json":
        print(json.dumps(Headings, ensure_ascii=False, indent=2))
        return
    print("Section\tLevel\tStartPage\tEndPage\tTitle")
    for Heading in Headings:
        print(
            f"{Heading['Section']}\t{Heading['Level']}\t"
            f"{Heading['StartPage']}\t{Heading['EndPage']}\t{Heading['Title']}"
        )


# ---------------------------------------------------------------------------
# Note validation
# ---------------------------------------------------------------------------

LinkPattern = re.compile(r"zotero://open-pdf/library/items/([A-Za-z0-9]+)\?page=(\d+)")


def CmdCheckNote(Args) -> None:
    HtmlPath = Path(Args.HtmlFile).expanduser()
    if not HtmlPath.exists():
        raise SystemExit(f"HTML file not found: {HtmlPath}")
    Html = HtmlPath.read_text(encoding="utf-8")
    Links = LinkPattern.findall(Html)
    Invalid = []
    Pages = set()
    for Key, PageText in Links:
        PageNumber = int(PageText)
        Pages.add(PageNumber)
        if Key != Args.Attachment:
            Invalid.append((Key, PageNumber, "wrong attachment key"))
        elif Args.Pages and not (1 <= PageNumber <= Args.Pages):
            Invalid.append((Key, PageNumber, "page out of range"))

    Sections = re.split(r"(?=<h2)", Html, flags=re.IGNORECASE)
    Missing = []
    for Section in Sections:
        Match = re.match(r"<h2[^>]*>(.*?)</h2>", Section, flags=re.IGNORECASE | re.DOTALL)
        if not Match:
            continue
        Title = re.sub(r"<[^>]+>", "", Match.group(1)).strip()
        if "原文索引" in Title or "论文信息" in Title or Title.startswith("1."):
            continue
        if not LinkPattern.search(Section):
            Missing.append(Title)

    HasIndex = bool(
        re.search(r"<h2[^>]*>[^<]*原文索引[^<]*</h2>", Html, flags=re.IGNORECASE)
    ) and "<table" in Html.lower()

    Warnings = []
    if Args.Text:
        Text = Path(Args.Text).expanduser().read_text(encoding="utf-8")
        PageTexts = ParsePageText(Text)
        for Match in re.finditer(r"<blockquote[^>]*>(.*?)</blockquote>", Html, flags=re.IGNORECASE | re.DOTALL):
            QuoteHtml = Match.group(1)
            Quote = re.sub(r"<[^>]+>", "", QuoteHtml)
            Quote = re.sub(r"\s+", " ", Quote).strip()
            if len(Quote) < 20:
                continue
            Tail = Html[Match.end():Match.end() + 500]
            LinkMatch = LinkPattern.search(Tail)
            if not LinkMatch:
                continue
            PageNumber = int(LinkMatch.group(2))
            PageText = PageTexts.get(PageNumber, "")
            NormalizedPage = re.sub(r"\s+", " ", PageText)
            Snippet = Quote[:40]
            if Snippet not in NormalizedPage:
                Warnings.append(
                    f"p.{PageNumber}: quote not found in text layer (image page or paraphrase?)"
                )

    print(f"LINKS\t{len(Links)}")
    print(f"PAGES\t{','.join(str(Page) for Page in sorted(Pages))}")
    print(f"INVALID_LINKS\t{len(Invalid)}")
    for Key, PageNumber, Reason in Invalid:
        print(f"  {Key} p.{PageNumber}: {Reason}")
    print(f"SECTIONS_WITHOUT_LINKS\t{len(Missing)}")
    for Title in Missing:
        print(f"  {Title}")
    print(f"HAS_INDEX_TABLE\t{HasIndex}")
    print(f"QUOTE_WARNINGS\t{len(Warnings)}")
    for Warning in Warnings:
        print(f"  {Warning}")

    if Invalid or not HasIndex:
        sys.exit(1)


# ---------------------------------------------------------------------------
# Note creation / update
# ---------------------------------------------------------------------------

def CmdNote(Args) -> None:
    HtmlPath = Path(Args.HtmlFile).expanduser()
    if not HtmlPath.exists():
        raise SystemExit(f"HTML file not found: {HtmlPath}")
    Html = HtmlPath.read_text(encoding="utf-8")
    if not Html.strip():
        raise SystemExit("HTML file is empty.")

    Item = {
        "itemType": "note",
        "parentItem": Args.Parent,
        "note": Html,
        "tags": [{"tag": Tag} for Tag in Args.Tags],
    }
    Payload = [Item]
    if Args.DryRun:
        print(json.dumps(Payload, ensure_ascii=False, indent=2))
        return

    Response = ApiRequest("POST", UsersPath("/items"), Payload)
    if not isinstance(Response, dict) or not Response.get("successful"):
        raise SystemExit(f"Unexpected response: {Response!r}")
    Successful = Response["successful"]
    First = Successful.get("0") or next(iter(Successful.values()))
    NoteKey = First.get("key")
    if not NoteKey:
        raise SystemExit(f"Could not find note key in response: {Response!r}")

    Note = ApiRequest("GET", UsersPath(f"/items/{NoteKey}"))
    NoteData = Note.get("data", {}) if isinstance(Note, dict) else {}
    Children = ApiRequest("GET", UsersPath(f"/items/{Args.Parent}/children"))
    Children = Children if isinstance(Children, list) else Children.get("data", [])
    NoteCount = sum(1 for Child in Children if Child.get("data", {}).get("itemType") == "note")

    print(f"NOTE_KEY\t{NoteKey}")
    print(f"PARENT\t{NoteData.get('parentItem', Args.Parent)}")
    print(f"TAGS\t{', '.join(Tag.get('tag', '') for Tag in NoteData.get('tags', []))}")
    print(f"NOTES_UNDER_PARENT\t{NoteCount}")
    print(f"OPEN_NOTE\tzotero://select/library/items/{NoteKey}")
    print(f"OPEN_PARENT\tzotero://select/library/items/{Args.Parent}")


def CmdAppendIndex(Args) -> None:
    MappingPath = Path(Args.Mapping).expanduser()
    if not MappingPath.exists():
        raise SystemExit(f"Mapping file not found: {MappingPath}")
    Mapping = json.loads(MappingPath.read_text(encoding="utf-8"))

    Rows = []
    for Entry in Mapping:
        Section = Entry.get("Section", "")
        PageNumber = Entry.get("Page", "")
        Content = Entry.get("Content", "")
        Link = f"zotero://open-pdf/library/items/{Args.Attachment}?page={PageNumber}"
        Rows.append(
            f'<tr><td>{Section}</td><td><a href="{Link}">p. {PageNumber}</a></td><td>{Content}</td></tr>'
        )
    Table = (
        "<h2>原文索引</h2>\n<table>\n"
        "<tr><th>章节</th><th>页码</th><th>关键内容</th></tr>\n"
        + "\n".join(Rows)
        + "\n</table>"
    )

    Note = ApiRequest("GET", UsersPath(f"/items/{Args.Note}"))
    NoteData = Note.get("data", {}) if isinstance(Note, dict) else {}
    NoteHtml = NoteData.get("note", "")
    Version = NoteData.get("version")
    if re.search(r"<h2[^>]*>[^<]*原文索引[^<]*</h2>", NoteHtml, flags=re.IGNORECASE):
        NoteHtml = re.sub(
            r"<h2[^>]*>[^<]*原文索引[^<]*</h2>.*?(?=<h2|$)",
            Table + "\n",
            NoteHtml,
            flags=re.IGNORECASE | re.DOTALL,
        )
    else:
        NoteHtml = NoteHtml.rstrip() + "\n\n" + Table

    ExtraHeaders = {}
    if Version is not None:
        ExtraHeaders["If-Unmodified-Since-Version"] = str(Version)
    ApiRequest(
        "PATCH",
        UsersPath(f"/items/{Args.Note}"),
        {"note": NoteHtml},
        ExtraHeaders=ExtraHeaders,
    )
    print(f"UPDATED_NOTE\t{Args.Note}")


def CmdGetNote(Args) -> None:
    Note = ApiRequest("GET", UsersPath(f"/items/{Args.Note}"))
    NoteData = Note.get("data", {}) if isinstance(Note, dict) else {}
    NoteHtml = NoteData.get("note", "")
    if Args.OutFile:
        OutPath = Path(Args.OutFile).expanduser()
        OutPath.write_text(NoteHtml, encoding="utf-8")
        print(f"WROTE\t{OutPath}")
    else:
        print(NoteHtml)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def Main() -> None:
    Parser = argparse.ArgumentParser(description="Zotero Local API helper")
    SubParsers = Parser.add_subparsers(dest="Command", required=True)

    SetupParser = SubParsers.add_parser("setup", help="authorize and save Local API credentials")
    SetupParser.add_argument("--root", dest="Root", default=DefaultRoot)
    SetupParser.add_argument("--app-name", dest="AppName", default=DefaultApp)
    SetupParser.set_defaults(Func=CmdSetup)

    SearchParser = SubParsers.add_parser("search", help="search items")
    SearchParser.add_argument("--query", dest="Query", required=True)
    SearchParser.add_argument("--limit", dest="Limit", type=int, default=10)
    SearchParser.set_defaults(Func=CmdSearch)

    FindParser = SubParsers.add_parser("find", help="show item and children, including PDF attachment key")
    FindParser.add_argument("--item", dest="Item", required=True)
    FindParser.set_defaults(Func=CmdFind)

    PageMapParser = SubParsers.add_parser("page-map", help="build a section-to-page map from extracted text")
    PageMapParser.add_argument("--text", dest="Text", required=True)
    PageMapParser.add_argument("--format", dest="Format", choices=["table", "json"], default="table")
    PageMapParser.set_defaults(Func=CmdPageMap)

    CheckParser = SubParsers.add_parser("check-note", help="validate PDF links and the index table")
    CheckParser.add_argument("--html-file", dest="HtmlFile", required=True)
    CheckParser.add_argument("--attachment", dest="Attachment", required=True)
    CheckParser.add_argument("--pages", dest="Pages", type=int, default=0)
    CheckParser.add_argument("--text", dest="Text", default="")
    CheckParser.set_defaults(Func=CmdCheckNote)

    NoteParser = SubParsers.add_parser("note", help="create a child note from HTML")
    NoteParser.add_argument("--parent", dest="Parent", required=True)
    NoteParser.add_argument("--html-file", dest="HtmlFile", required=True)
    NoteParser.add_argument("--tags", dest="Tags", nargs="*", default=["note"])
    NoteParser.add_argument("--dry-run", dest="DryRun", action="store_true")
    NoteParser.set_defaults(Func=CmdNote)

    AppendParser = SubParsers.add_parser("append-index", help="add or replace the 原文索引 table in a note")
    AppendParser.add_argument("--note", dest="Note", required=True)
    AppendParser.add_argument("--attachment", dest="Attachment", required=True)
    AppendParser.add_argument("--mapping", dest="Mapping", required=True)
    AppendParser.set_defaults(Func=CmdAppendIndex)

    GetParser = SubParsers.add_parser("get-note", help="export a note's HTML")
    GetParser.add_argument("--note", dest="Note", required=True)
    GetParser.add_argument("--out-file", dest="OutFile", default="")
    GetParser.set_defaults(Func=CmdGetNote)

    Args = Parser.parse_args()
    Args.Func(Args)


if __name__ == "__main__":
    Main()

#!/usr/bin/env python3
"""PdfSink - receive PDF bytes POSTed by a browser page and write them to a run directory.

The browser page is usually driven by the browse MCP.  Chrome's "ask where to save"
setting makes the download manager awkward, so GetPaper instead fetches the PDF
inside the page (with the user's cookies) and POSTs the raw bytes here.

Usage:
    python3 PdfSink.py --dir /tmp/GetPaper/20261208-101500 \
        --state /tmp/GetPaper/20261208-101500/sink.json

The script binds 127.0.0.1 on a random port, writes a state file containing
{pid, port, token, dir, urlBase}, and keeps serving until it is killed or idle
for --idle-seconds.  The browser POSTs to:

    http://127.0.0.1:<port>/<token>/<percent-encoded-filename>

Only files that start with %PDF- and contain %%EOF near the end are kept as
<name>.pdf; everything else is written as <name>.bin for inspection and logged
as an error.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

DEFAULT_MAX_MB = 512
CHUNK = 1024 * 256


def utc_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def eprint(*args: object) -> None:
    print(*args, file=sys.stderr, flush=True)


def safe_filename(raw: str) -> str:
    """Return a safe basename ending in .pdf, allowing Unicode letters."""
    name = unquote(raw or "").strip()
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "_", name)
    name = name.strip(" .")
    if not name:
        name = "paper"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    if len(name) > 150:
        stem = name[:-4]
        name = stem[:140] + ".pdf"
    if name in (".pdf", "..pdf"):
        name = "paper.pdf"
    return name


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(2, 10000):
        candidate = path.with_name(f"{stem}-{i}{suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{stem}-{secrets.token_hex(4)}{suffix}")


class SinkState:
    def __init__(self, directory: Path, token: str, max_bytes: int, log_path: Path):
        self.dir = directory
        self.token = token
        self.max_bytes = max_bytes
        self.log_path = log_path
        self.lock = threading.Lock()
        self.last_activity = time.time()
        self.count = 0
        self.ok_count = 0

    def log(self, entry: dict) -> None:
        entry = {"time": utc_now(), **entry}
        line = json.dumps(entry, ensure_ascii=False)
        with self.lock:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        print(line, flush=True)

    def receive(self, raw_name: str, length: int, reader) -> dict:
        name = safe_filename(raw_name)
        tmp = self.dir / f".upload-{secrets.token_hex(8)}.part"
        sha = hashlib.sha256()
        first = b""
        tail = b""
        written = 0
        try:
            with open(tmp, "wb") as fh:
                remaining = length
                while remaining > 0:
                    chunk = reader.read(min(CHUNK, remaining))
                    if not chunk:
                        break
                    if not first:
                        first = chunk[:5]
                    tail = (tail + chunk)[-4096:]
                    sha.update(chunk)
                    fh.write(chunk)
                    written += len(chunk)
                    remaining -= len(chunk)
            complete = written == length
            is_pdf = complete and first == b"%PDF-" and b"%%EOF" in tail
            target_name = name if is_pdf else name[:-4] + ".bin"
            target = unique_path(self.dir / target_name)
            os.replace(tmp, target)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        finally:
            self.last_activity = time.time()

        with self.lock:
            self.count += 1
            if is_pdf:
                self.ok_count += 1

        result = {
            "ok": is_pdf,
            "name": target.name,
            "path": str(target),
            "bytes": written,
            "expectedBytes": length,
            "sha256": sha.hexdigest(),
        }
        if not complete:
            result["reason"] = "incomplete_body"
        elif not is_pdf:
            result["reason"] = "not_a_pdf"
        self.log(result)
        return result


def make_handler(state: SinkState):
    class Handler(BaseHTTPRequestHandler):
        timeout = 180

        def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
            pass

        def _cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Cache-Control", "no-store")

        def _json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors_headers()
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self._cors_headers()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            if urlparse(self.path).path == "/health":
                self._json(200, {"ok": True, "count": state.count, "okCount": state.ok_count})
            else:
                self._json(404, {"ok": False, "error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
            if len(parts) != 2 or not hmac.compare_digest(parts[0], state.token):
                self._json(403, {"ok": False, "error": "bad token"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0:
                self._json(411, {"ok": False, "error": "Content-Length required"})
                return
            if length > state.max_bytes:
                self._json(413, {"ok": False, "error": "too large"})
                return
            try:
                result = state.receive(parts[1], length, self.rfile)
            except Exception as exc:  # noqa: BLE001
                eprint("PdfSink receive failed:", exc)
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._json(201 if result.get("ok") else 415, result)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Receive browser-fetched PDFs into a run directory.")
    parser.add_argument("--dir", required=True, help="Directory where PDFs are written.")
    parser.add_argument("--state", default=None, help="State JSON path (default: <dir>/sink.json).")
    parser.add_argument("--port", type=int, default=0, help="0 picks a free port.")
    parser.add_argument("--token", default=None, help="Optional fixed token (default: random).")
    parser.add_argument("--idle-seconds", type=int, default=900, help="Exit after this many idle seconds (0 = never).")
    parser.add_argument("--max-files", type=int, default=0, help="Exit after this many POSTs (0 = unlimited).")
    parser.add_argument("--max-mb", type=int, default=DEFAULT_MAX_MB, help="Maximum accepted body size in MB.")
    args = parser.parse_args()

    directory = Path(args.dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    state_path = Path(args.state).expanduser().resolve() if args.state else directory / "sink.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)

    token = args.token or secrets.token_urlsafe(18)
    state = SinkState(directory, token, args.max_mb * 1024 * 1024, directory / "sink.log")

    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(state))
    server.daemon_threads = True
    server.allow_reuse_address = True
    port = server.server_address[1]

    state_payload = {
        "pid": os.getpid(),
        "port": port,
        "token": token,
        "dir": str(directory),
        "urlBase": f"http://127.0.0.1:{port}/{token}/",
        "startedAt": utc_now(),
    }
    tmp_state = state_path.with_suffix(state_path.suffix + ".tmp")
    with open(tmp_state, "w", encoding="utf-8") as fh:
        json.dump(state_payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_state, state_path)
    print(json.dumps(state_payload, ensure_ascii=False), flush=True)

    stop = threading.Event()

    def shutdown() -> None:
        if stop.is_set():
            return
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    def on_signal(_signum: int, _frame: object) -> None:
        shutdown()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    def monitor() -> None:
        while not stop.is_set():
            time.sleep(2)
            if args.max_files and state.count >= args.max_files:
                shutdown()
                return
            if args.idle_seconds and time.time() - state.last_activity > args.idle_seconds:
                shutdown()
                return

    threading.Thread(target=monitor, daemon=True).start()

    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        try:
            server.server_close()
        except OSError:
            pass
        state_payload["stoppedAt"] = utc_now()
        state_payload["count"] = state.count
        state_payload["okCount"] = state.ok_count
        try:
            with open(state_path, "w", encoding="utf-8") as fh:
                json.dump(state_payload, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass
        eprint("PdfSink stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

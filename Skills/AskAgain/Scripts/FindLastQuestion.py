#!/usr/bin/env python3
"""Find the most recent question tool call in the current OpenCode session."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from typing import Any

PageSize = 100
DefaultMaxMessages = 2000


def Fail(Message: str) -> None:
    print(f"Error: {Message}", file=sys.stderr)
    raise SystemExit(1)


def FindOpencode() -> str:
    Found = shutil.which("opencode")
    if Found:
        return Found
    Fallback = Path.home() / ".opencode" / "bin" / "opencode"
    if Fallback.is_file():
        return str(Fallback)
    Fail("opencode CLI not found; add it to PATH or install OpenCode.")


def FetchPage(Opencode: str, SessionId: str, Cursor: str | None) -> dict[str, Any]:
    if Cursor:
        Query = urllib.parse.urlencode({"limit": PageSize, "cursor": Cursor})
    else:
        Query = urllib.parse.urlencode({"limit": PageSize, "order": "desc"})
    ApiPath = f"/api/session/{urllib.parse.quote(SessionId, safe='')}/message?{Query}"
    Result = subprocess.run([Opencode, "api", "get", ApiPath], capture_output=True, text=True)
    if Result.returncode != 0:
        Detail = (Result.stderr or Result.stdout).strip()
        Fail(f"opencode api failed: {Detail[:500]}")
    try:
        return json.loads(Result.stdout)
    except json.JSONDecodeError:
        Fail(f"unexpected API response: {Result.stdout[:500]}")


def ExtractError(State: dict[str, Any]) -> str | None:
    Error = State.get("error")
    if isinstance(Error, dict):
        return str(Error.get("message") or Error)
    if Error:
        return str(Error)
    return None


def CollectCandidates(Opencode: str, SessionId: str, MaxMessages: int) -> list[dict[str, Any]]:
    Candidates: list[dict[str, Any]] = []
    Cursor: str | None = None
    Seen = 0
    while Seen < MaxMessages:
        Page = FetchPage(Opencode, SessionId, Cursor)
        Messages = Page.get("data")
        if not isinstance(Messages, list):
            Fail("unexpected API response: missing data array")
        for Message in Messages:
            Seen += 1
            for Part in Message.get("content", []) or []:
                if Part.get("type") != "tool" or Part.get("name") != "question":
                    continue
                State = Part.get("state") or {}
                Input = State.get("input") or {}
                Questions = Input.get("questions")
                if not isinstance(Questions, list) or not Questions:
                    continue
                Headers = [str(Item.get("header") or "") for Item in Questions if isinstance(Item, dict)]
                Candidates.append(
                    {
                        "Index": len(Candidates) + 1,
                        "MessageId": Message.get("id"),
                        "Created": (Message.get("time") or {}).get("created"),
                        "Status": State.get("status"),
                        "Error": ExtractError(State),
                        "QuestionCount": len(Questions),
                        "Headers": Headers,
                        "Questions": Questions,
                    }
                )
            if Seen >= MaxMessages:
                break
        Cursor = (Page.get("cursor") or {}).get("next")
        if not Cursor:
            break
    return Candidates


def ChooseCandidate(Candidates: list[dict[str, Any]], Index: int | None) -> dict[str, Any]:
    if Index is not None:
        if Index < 1 or Index > len(Candidates):
            Fail(f"--Index {Index} is out of range (1..{len(Candidates)}).")
        return Candidates[Index - 1]
    for Candidate in Candidates:
        if Candidate.get("Status") != "completed":
            return Candidate
    return Candidates[0]


def PrintList(Candidates: list[dict[str, Any]]) -> None:
    Summary = [
        {
            "Index": Candidate["Index"],
            "MessageId": Candidate["MessageId"],
            "Created": Candidate["Created"],
            "Status": Candidate["Status"],
            "Error": Candidate["Error"],
            "QuestionCount": Candidate["QuestionCount"],
            "Headers": Candidate["Headers"],
        }
        for Candidate in Candidates
    ]
    print(json.dumps(Summary, ensure_ascii=False, indent=2))


def PrintQuestionInput(Candidate: dict[str, Any]) -> None:
    print(json.dumps({"questions": Candidate["Questions"]}, ensure_ascii=False, indent=2))


def Main() -> None:
    Parser = argparse.ArgumentParser(
        add_help=False,
        description="Find the most recent question tool call in an OpenCode session.",
    )
    Parser.add_argument("--SessionId", default=os.environ.get("OPENCODE_SESSION_ID"))
    Parser.add_argument("--Index", type=int, default=None, help="Select the Nth most recent question (1-based).")
    Parser.add_argument("--List", action="store_true", help="List question candidates instead of printing one input.")
    Parser.add_argument("--MaxMessages", type=int, default=DefaultMaxMessages)
    Parser.add_argument("--Help", action="store_true")
    Args = Parser.parse_args()

    if Args.Help:
        Parser.print_help()
        return

    if not Args.SessionId:
        Fail("OPENCODE_SESSION_ID is not set; pass --SessionId.")

    Opencode = FindOpencode()
    Candidates = CollectCandidates(Opencode, Args.SessionId, max(1, Args.MaxMessages))
    if not Candidates:
        Fail(f"no question tool call found in session {Args.SessionId} (scanned up to {Args.MaxMessages} messages).")

    if Args.List:
        PrintList(Candidates)
        return

    Candidate = ChooseCandidate(Candidates, Args.Index)
    PrintQuestionInput(Candidate)


if __name__ == "__main__":
    Main()

#!/usr/bin/env python3
"""Collect, import and replay private SDK adoption evidence."""

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import plistlib
import shutil
import sys

from archive import (
    UTC,
    atomic,
    blob,
    boundaries,
    contents,
    digest,
    encode,
    locked,
    previous,
    read,
    save,
)
from collect import acquire
from current_report import command as current_report
from dashboard import write_report
from imports import KINDS, historical, import_file
from metrics import derive

DEFAULT = Path.home() / ".local/share/sdk-adoption"
BASE = Path(__file__).resolve().parent


def manifest(root, requests):
    resolved = []
    for r in requests:
        if r["kind"] == "downloads" and "sha256" not in r:
            old = root / "cache" / digest(r["url"].encode())
            if old.exists():
                cached = read(old)
                r = {**cached, "status": "stale", "latest_attempt": r}
        resolved.append(r)
    return dict(
        schema=1,
        method="monthly-evidence-v2"
        if any(r["kind"] == "pypistats_calendar" for r in requests)
        else "monthly-evidence-v1",
        requests=resolved,
        imports=[read(p) for p in sorted((root / "imports").glob("*/*.json"))],
        history=[read(p) for p in sorted((root / "history").glob("*.json"))],
    )


def report(root, m, month):
    if m.get("schema") != 1 or m.get("method") not in {
        "monthly-evidence-v1",
        "monthly-evidence-v2",
    }:
        raise ValueError("Unsupported manifest schema or method")
    d = derive(root, m, month)
    before = derive(root, m, previous(boundaries(month)[0]))
    by_name = {p["distribution"]: p for p in before["packages"]}
    for p in d["packages"]:
        old = by_name.get(p["distribution"])
        if p["coverage"] == "complete" and old and old["coverage"] == "complete":
            p["change"] = p["observed_downloads"] - old["observed_downloads"]
    return d


def schedule(root, dest, day, hour):
    gh = shutil.which("gh")
    search_path = "/usr/bin:/bin:/usr/sbin:/sbin"
    if gh:
        search_path = str(Path(gh).absolute().parent) + ":" + search_path
    spec = dict(
        Label="org.sdk-adoption.monthly",
        WorkingDirectory=str(BASE),
        ProgramArguments=[
            sys.executable,
            str(BASE / "adoption.py"),
            "--data",
            str(root),
            "run",
            "--months",
            "3",
        ],
        StartCalendarInterval=dict(Day=day, Hour=hour, Minute=0),
        EnvironmentVariables={"PATH": search_path},
        StandardOutPath=str(root / "monthly.log"),
        StandardErrorPath=str(root / "monthly-error.log"),
    )
    atomic(dest, plistlib.dumps(spec))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--data", type=Path, default=Path(os.getenv("SDK_ADOPTION_DATA", DEFAULT))
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    current = sub.add_parser("current", help="Report current MultiCloud-Py adoption evidence")
    current.add_argument("--snapshot", type=Path, help="Use a saved current snapshot offline")
    current.add_argument("--ledger", type=Path, help="Use a reviewed public evidence ledger (JSON)")
    run = sub.add_parser(
        "run", help="Collect public evidence and produce completed UTC months"
    )
    run.add_argument("--month", default=previous(dt.datetime.now(UTC).date()))
    run.add_argument(
        "--months", type=int, default=1, choices=range(1, 25), metavar="1..24"
    )
    rebuild = sub.add_parser(
        "rebuild", help="Use the last public collection and current imports, offline"
    )
    rebuild.add_argument("--month", required=True)
    replay = sub.add_parser(
        "replay", help="Verify an archived report against its frozen inputs"
    )
    replay.add_argument("directory", type=Path)
    imp = sub.add_parser("import")
    imp.add_argument("kind", choices=KINDS + ("history",))
    imp.add_argument("path", type=Path)
    sch = sub.add_parser("schedule", help="Generate a macOS LaunchAgent property list")
    sch.add_argument("output", type=Path)
    sch.add_argument("--day", type=int, choices=range(1, 29), default=10)
    sch.add_argument("--hour", type=int, choices=range(24), default=9)
    a = p.parse_args()
    root = a.data.expanduser().resolve()
    with locked(root):
        if a.cmd == "current":
            dest = current_report(root, a.snapshot, a.ledger)
            print(dest / "index.html")
            return 2 if read(dest / "report.json")["incomplete"] else 0
        elif a.cmd == "import":
            if a.kind == "history":
                historical(root, a.path)
            else:
                import_file(root, a.kind, a.path)
            print("Imported. Rebuild the relevant month to include it.")
        elif a.cmd == "schedule":
            schedule(root, a.output, a.day, a.hour)
        elif a.cmd == "replay":
            m = read(a.directory / "manifest.json")
            expected = read(a.directory / "metrics.json")
            actual = report(root, m, expected["month"])
            if actual != expected:
                raise ValueError("Report differs from archived inputs")
            print("Verified metrics from frozen evidence:", a.directory)
        else:
            start, end = boundaries(a.month)
            if end > dt.datetime.now(UTC).date():
                raise ValueError("Choose a completed UTC month")
            current = root / "collection.json"
            if a.cmd == "run":
                months = [a.month]
                for _ in range(1, a.months):
                    months.append(previous(boundaries(months[-1])[0]))
                requests = acquire(root, months)
                key = blob(root, encode(requests))
                save(current, {"requests": key})
            else:
                requests = (
                    json.loads(contents(root, read(current)["requests"]))
                    if current.exists()
                    else []
                )
            m = manifest(root, requests)
            month = a.month
            for _ in range(getattr(a, "months", 1)):
                d = report(root, m, month)
                dest = write_report(root, d, m)
                print(dest / "index.html")
                month = previous(boundaries(month)[0])
            return (
                0
                if any(r["status"] == "available" for r in requests)
                or a.cmd == "rebuild"
                else 2
            )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError, TypeError) as error:
        sys.exit(f"Collection could not finish: {error}")

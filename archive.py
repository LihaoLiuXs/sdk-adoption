"""Content-addressed private evidence and atomic files. Python 3.11+."""

import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

UTC = dt.timezone.utc
SCHEMA = 1


def now():
    return dt.datetime.now(UTC).isoformat(timespec="seconds")


def boundaries(month):
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError("Use YYYY-MM for the reporting month")
    start = dt.date.fromisoformat(month + "-01")
    end = (start + dt.timedelta(days=32)).replace(day=1)
    return start, end


def previous(day):
    return (day.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")


def encode(obj):
    return (
        json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        temp = f.name
    os.replace(temp, path)


def save(path, obj):
    atomic(path, encode(obj))


def read(path):
    return json.loads(path.read_bytes())


def blob(root, data):
    key = digest(data)
    path = root / "raw" / key
    if not path.exists():
        atomic(path, data)
    return key


def contents(root, key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Invalid artifact reference")
    raw = (root / "raw" / key).read_bytes()
    if digest(raw) != key:
        raise ValueError("Evidence checksum mismatch")
    return raw


@contextlib.contextmanager
def locked(root):
    os.umask(0o077)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if Path(__file__).resolve().parent in [root.resolve(), *root.resolve().parents]:
        raise ValueError("Choose a private data directory outside the source checkout")
    with (root / "lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield

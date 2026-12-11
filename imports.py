"""Import private evidence. Only a projection of a provider file enters reporting."""

import csv
import datetime as dt
import io
import json
import re
import zipfile
from pathlib import PurePosixPath

from archive import UTC, blob, digest, encode, now, save
from collect import GROUP

KINDS = ("scarf-events", "scarf-companies", "confirmations", "reviews", "runtime")
TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:/ -]{0,160}")
DOMAIN = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
)


def field(row, key, pattern=TOKEN, optional=False):
    val = str(row.get(key) or "").strip()
    if not val and optional:
        return ""
    if not pattern.fullmatch(val) or "://" in val:
        raise ValueError("Invalid or missing " + key)
    return val


def date(value):
    return dt.date.fromisoformat(value).isoformat()


def utc(value):
    t = dt.datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("Event timestamp needs a UTC offset")
    return t.astimezone(UTC).isoformat()


def choice(row, key, values):
    if row.get(key) not in values:
        raise ValueError(f"{key} must be one of {', '.join(values)}")
    return row[key]


def flag(name, domain, connection):
    if domain == "salesforce.com" or domain.endswith(".salesforce.com"):
        return "internal"
    if not domain:
        return "unmatched or locked"
    if connection == "hosting" or domain in {
        "amazon.com",
        "amazonaws.com",
        "google.com",
        "microsoft.com",
        "cloudflare.com",
    }:
        return "possible shared infrastructure"
    return "provider attribution, identity unreviewed"


def normalize(kind, r):
    if (
        r.get("mock") in (True, "true", "1")
        or r.get("evidence_origin", "real") != "real"
    ):
        raise ValueError("Use an isolated test data directory for fixtures")
    if kind == "scarf-events":
        package = str(r.get("package", ""))
        if (
            not re.fullmatch(re.escape(GROUP) + r":[\w.-]+", package)
            or "pixel" in str(r.get("type", "")).lower()
        ):
            raise ValueError(
                "Require package in exact group:artifact format and a package event"
            )
        locked = str(r.get("mtc_quota_exceeded", "")).lower() in {"1", "true", "t"}
        domain = "" if locked else field(r, "origin_domain", DOMAIN, True)
        org = "" if locked else field(r, "origin_company", optional=True)
        return dict(
            project="java",
            id=field(r, "id"),
            time=utc(r["time"]),
            package=package,
            event_type=field(r, "type"),
            version=field(r, "version", optional=True),
            organization=org,
            domain=domain,
            confidence=field(r, "confidence", optional=True),
            review=flag(org, domain, r.get("origin_connection_type")),
            public_naming=False,
        )
    if kind == "scarf-companies":
        # A provider workspace rollup has no inherent SDK filter.
        return dict(
            company_name=field(r, "company_name", optional=True),
            company_domain=field(r, "company_domain", DOMAIN, True),
            stage=field(r, "funnel_stage"),
            last_seen=date(r["last_seen"][:10]),
            scope="workspace rollup, artifact scope unknown",
        )
    project = choice(r, "project", ("python", "java"))
    if kind == "runtime":
        if project != "python" or str(r.get("operation_succeeded")).lower() != "true":
            raise ValueError("Require a successful Python operation")
        return dict(
            project=project,
            id=field(r, "id"),
            time=utc(r["event_time"]),
            sdk_version=field(r, "sdk_version"),
            service=field(r, "service"),
            provider=field(r, "provider"),
        )
    if kind == "confirmations":
        choice(r, "confidential_use", ("yes",))
        return dict(
            project=project,
            organization=field(r, "organization"),
            domain=field(r, "domain", DOMAIN),
            observed=date(r["evidence_date"]),
            evidence=field(r, "reference"),
            environment=choice(
                r,
                "environment",
                ("evaluation", "development", "test", "production", "unspecified"),
            ),
            review=choice(r, "verification", ("verified", "unverified")),
            relationship=choice(
                r, "relationship", ("independent", "internal", "unknown")
            ),
            public_naming=choice(r, "public_naming", ("yes", "no")),
        )
    repo = field(r, "repository", re.compile(r"[\w.-]+/[\w.-]+")).lower()
    decision = choice(r, "decision", ("accepted", "rejected", "needs_review"))
    basis = choice(
        r,
        "basis",
        (
            "dependency",
            "resolved_lock",
            "corroborated_import",
            "demo",
            "fork",
            "index",
            "unrelated",
            "discussion",
            "other",
        ),
    )
    relationship = choice(r, "relationship", ("independent", "internal", "unknown"))
    if decision == "accepted" and (
        basis not in {"dependency", "resolved_lock", "corroborated_import"}
        or relationship != "independent"
        or repo.startswith("salesforce/")
    ):
        raise ValueError(
            "Acceptance requires inspected independent dependency evidence"
        )
    return dict(
        project=project,
        repository=repo,
        revision=field(r, "revision", re.compile("[a-f0-9]{40}")),
        path=field(r, "path"),
        observed=date(r["evidence_date"]),
        decision=decision,
        basis=basis,
        relationship=relationship,
        rationale=field(r, "rationale"),
    )


def import_file(root, kind, path):
    data = path.read_bytes()
    records = (
        json.loads(data)
        if path.suffix.lower() == ".json"
        else list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    )
    if not isinstance(records, list) or not records:
        raise ValueError("Expected nonempty JSON array or CSV rows")
    clean = []
    for i, row in enumerate(records, 1):
        try:
            clean.append(normalize(kind, row))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"Invalid {kind} row {i}: {e}") from None
    key = digest(data)
    path = root / "imports" / kind / (key + ".json")
    if not path.exists():
        save(
            path,
            dict(
                schema=1,
                kind=kind,
                source_sha256=key,
                imported=now(),
                rows=blob(root, encode(clean)),
            ),
        )


def historical(root, path):
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("Research_Bundle/MANIFEST.json"))
        entries = {}
        for item in manifest["files"]:
            name = item["path"]
            if (
                PurePosixPath(name).is_absolute()
                or ".." in PurePosixPath(name).parts
                or name in entries
            ):
                raise ValueError("Unexpected manifest path")
            data = z.read("Research_Bundle/" + name)
            if digest(data) != item["sha256"] or len(data) != item["bytes"]:
                raise ValueError("Historical evidence checksum mismatch")
            entries[name] = blob(root, data)
        record = dict(
            schema=1,
            archive_sha256=digest(path.read_bytes()),
            manifest=blob(root, encode(manifest)),
            files=entries,
        )
        dest = root / "history" / (record["archive_sha256"] + ".json")
        save(dest, record)
        return dest

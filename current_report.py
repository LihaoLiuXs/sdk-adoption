"""Render a private organization ledger alongside its discovery evidence."""

import datetime as dt
from urllib.parse import urlsplit

from archive import atomic, digest, encode, read, save
from collect import REPO
from current import discover
from dashboard import e, page, table
from imports import DOMAIN

KINDS = {"manifest", "application_import", "release_notice", "workload_statement"}


def public_url(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Expected an HTTPS evidence URL")
    return value


def organizations(rows, names, start, end):
    """Group human-verified evidence by the organization's canonical domain."""
    groups = {}
    if not isinstance(rows, list):
        raise ValueError("The current evidence ledger must be a JSON array")
    for row in rows:
        domain = row["domain"].lower().strip()
        if not DOMAIN.fullmatch(domain) or row["kind"] not in KINDS:
            raise ValueError("Invalid domain or evidence kind in current ledger")
        if (
            row["relationship"] not in {"internal", "external"}
            or row["package"] not in names
        ):
            raise ValueError(
                "A verified relationship and known SDK package are required"
            )
        for field in ("organization", "claim", "reviewer"):
            if not isinstance(row[field], str) or not row[field].strip():
                raise ValueError("Missing " + field + " in current ledger")
        public_url(row["evidence_url"])
        public_url(row["ownership_url"])
        activity = dt.date.fromisoformat(row["activity_date"])
        observation = dt.date.fromisoformat(row["observed_date"])
        if observation < activity:
            raise ValueError("Evidence check precedes activity")
        if not start <= activity <= end:
            continue
        group = groups.setdefault(
            domain,
            dict(
                organization=row["organization"],
                domain=domain,
                relationship=row["relationship"],
                label="Integrated",
                evidence=[],
            ),
        )
        if row["relationship"] != group["relationship"]:
            raise ValueError("Conflicting ownership for " + domain)
        if row not in group["evidence"]:
            group["evidence"].append(row)
        if row["kind"] == "workload_statement":
            group["label"] = "Confirmed use"
    return [groups[k] for k in sorted(groups)]


def link(url, title):
    return f'<a href="{e(public_url(url))}">{e(title)}</a>'


def command(root, snapshot=None, ledger=None):
    base = root / "current"
    data = read(snapshot) if snapshot else discover(root)
    if data["method"] != "current-public-evidence-v1":
        raise ValueError("Unknown current snapshot format")
    snapshot_id = digest(encode(data))
    save(base / "snapshots" / (snapshot_id + ".json"), data)
    ledger_file = ledger or base / "ledger.json"
    reviewed = read(ledger_file) if ledger or ledger_file.exists() else {}
    if not isinstance(reviewed, dict):
        raise ValueError(
            "Expected a ledger object with evidence and candidate_reviews arrays"
        )
    records = reviewed.get("evidence", [])
    notes = reviewed.get("candidate_reviews", [])
    if not isinstance(notes, list):
        raise ValueError("Expected a list of candidate reviews")
    for note in notes:
        public_url(note["url"])
        dt.date.fromisoformat(note["observed_date"])
        if not all(
            isinstance(note.get(k), str) and note[k].strip()
            for k in ("subject", "finding", "reviewer")
        ):
            raise ValueError(
                "Each candidate review needs a subject, finding and reviewer"
            )
    start = dt.date.fromisoformat(data["window_start"])
    end = dt.datetime.fromisoformat(data["started"]).date()
    groups = organizations(records, data["names"], start, end)
    coverage = [
        {
            "source": r["source"],
            "check": r.get("query", r.get("start", "")),
            "status": r["status"],
            "matches": len(r["items"]),
        }
        for r in data["sources"]
    ]
    files = {}
    release_rows = []
    issue_urls = set()
    for source in data["sources"]:
        for item in source["items"]:
            if source["source"] == "github_code":
                files.setdefault(item["repository"], {})[item["url"]] = item["path"]
            elif source["source"] == "pypi_release_metadata":
                release_rows.append(item)
            elif source["source"] == "github_issues":
                issue_urls.add(item["url"])

    failures = [r["url"] for r in data["receipts"] if r["status"] != "available"]
    incomplete = bool(failures) or any(c["status"] != "available" for c in coverage)
    report = dict(
        snapshot=snapshot_id,
        organizations=groups,
        coverage=coverage,
        inventory_or_fetch_failures=failures,
        incomplete=incomplete,
        files=files,
        release_candidates=release_rows,
        issue_urls=sorted(issue_urls),
        reviewed_records=records,
        candidate_reviews=notes,
    )
    revision = digest(encode(report))[:20]
    dest = base / "reports" / str(end) / revision
    save(dest / "report.json", report)
    save(dest / "ledger.json", {"evidence": records, "candidate_reviews": notes})
    body = [
        f'<h1>MultiCloud-Py adoption evidence</h1><p>{start} through {e(data["started"])} (UTC). '
        f'{len(data["names"])} verified distributions.</p>',
        f"<h2>{len(groups)} verified organizations in the public evidence ledger</h2>",
        "<p>Private adopters and individual users are unknown. Search hits require review.</p>",
    ]
    for group in groups:
        body.append(
            f'<h3>{e(group["organization"])} · {e(group["label"])}</h3>'
            f'<p>{e(group["relationship"])} · {e(group["domain"])}</p><ul>'
        )
        for row in group["evidence"]:
            proof = link(row["evidence_url"], "Evidence")
            owner = link(row["ownership_url"], "Ownership")
            body.append(
                f'<li>{e(row["activity_date"])} · {e(row["package"])} · '
                f'{e(row["claim"])} · {proof} · {owner}</li>'
            )
        body.append("</ul>")
    body.append("<h2>Reviewed leads and evidence</h2><ul>")
    for note in notes:
        body.append(
            f'<li>{link(note["url"], note["subject"])} · {e(note["observed_date"])} · '
            f'{e(note["finding"])}</li>'
        )
    body.append("</ul><h2>Public repository matches</h2>")
    for repo, hits in sorted(files.items()):
        kind = "Publisher" if repo.lower() == REPO else "Candidate"
        body.append(
            f"<details><summary>{kind} · {e(repo)} ({len(hits)} files)</summary><ul>"
        )
        body.extend(
            "<li>" + link(url, path) + "</li>" for url, path in sorted(hits.items())
        )
        body.append("</ul></details>")
    body.extend(
        [
            "<h2>PyPI release candidates</h2>",
            table(
                ["Package", "Version", "Requirement"],
                [(r["name"], r["version"], r["requirement"]) for r in release_rows],
            ),
            f"<h2>Public issue and pull request matches ({len(issue_urls)})</h2><ul>",
        ]
    )
    body.extend(
        "<li>" + link(u, u.removeprefix("https://github.com/")) + "</li>"
        for u in sorted(issue_urls)
    )
    body.extend(
        [
            "</ul><h2>Collection coverage</h2>",
            (
                "<p>Some checks were partial or unavailable.</p>"
                if incomplete
                else "<p>All recorded queries completed within their configured limits.</p>"
            ),
            table(
                ["Source", "Query or interval start", "Status", "Returned matches"],
                [
                    (c["source"], c["check"], c["status"], c["matches"])
                    for c in coverage
                ],
            ),
            f"<p>{len(failures)} failed acquisition requests. "
            f'<a href="report.json">Report data</a> · '
            f'<a href="ledger.json">Reviewed ledger</a> · '
            f'<a href="../../../snapshots/{snapshot_id}.json">Source snapshot</a></p>',
        ]
    )
    atomic(dest / "index.html", page("Current MultiCloud-Py adoption", "".join(body)))
    return dest

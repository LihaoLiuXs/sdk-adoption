"""Derive scoped observations from one immutable input manifest, without network I/O."""

import datetime as dt
import json
import re
from urllib.parse import urlsplit

from archive import boundaries, contents
from collect import normalized
from public_sources import enrich


def series(data, name, start, end):
    if data.get("type") != "overall_downloads" or normalized(data["package"]) != name:
        raise ValueError("Unexpected download series identity")
    observations = {}
    for row in data["data"]:
        day = dt.date.fromisoformat(row["date"])
        if row["category"] != "without_mirrors" or not start <= day < end:
            continue
        count = row["downloads"]
        if type(count) is not int or count < 0 or day in observations:
            raise ValueError("Invalid or duplicate daily count")
        observations[day] = count
    return dict(
        observed_downloads=sum(observations.values()) if observations else None,
        reported_days=len(observations),
        expected_days=(end - start).days,
        active_days=sum(v > 0 for v in observations.values()),
        coverage="complete"
        if len(observations) == (end - start).days
        else ("partial" if observations else "unknown"),
    )


def candidates(data, kind, sdk):
    for row in data["items"]:
        if kind == "search_issues":
            repo = urlsplit(row["repository_url"]).path.removeprefix("/repos/")
        else:
            repo = (row.get("repository") or row)["full_name"]
        url = row["html_url"]
        if not url.startswith("https://github.com/") or "?" in url:
            continue
        yield dict(
            project=sdk,
            repository=repo,
            source=url,
            path=row.get("path", ""),
            blob_sha=row.get("sha", ""),
            decision="needs_review",
        )


def derive(root, m, month):
    start, end = boundaries(month)

    def unpack(key):
        return json.loads(contents(root, key))

    health = []
    packages = {}
    hits = {}
    for r in m["requests"]:
        kind, name = r["kind"], r["subject"]
        status = r["status"]
        ref = r.get("sha256")
        if kind in ("metadata", "downloads"):
            pkg = packages.setdefault(
                name,
                dict(
                    distribution=name,
                    observed_downloads=None,
                    reported_days=0,
                    expected_days=(end - start).days,
                    coverage="unknown",
                    published=None,
                    registry_version=None,
                    downloads_version=None,
                    source="PyPIStats without_mirrors",
                ),
            )
        if ref:
            raw = contents(root, ref)
            try:
                if kind == "metadata" and status == "available":
                    data = json.loads(raw)
                    pkg["registry_version"] = data["info"]["version"]
                    dates = [
                        f["upload_time_iso_8601"][:10]
                        for files in data["releases"].values()
                        for f in files
                    ]
                    pkg["published"] = min(dates) if dates else None
                elif kind == "downloads":
                    payload = json.loads(raw)
                    if m["method"] == "monthly-evidence-v2" and not any(
                        r["category"] == "without_mirrors" for r in payload["data"]
                    ):
                        raise ValueError("No qualifying source series")
                    pkg.update(
                        series(payload, name, start, end),
                        evidence=ref,
                        fetched=r["fetched"],
                    )
                    if status == "stale":
                        pkg["coverage"] = "stale"
                elif kind == "releases":
                    for release in json.loads(raw):
                        haystack = (
                            (release.get("name") or "")
                            + " "
                            + (release.get("body") or "")
                        )
                        term = (
                            r"\bmulticloud[-_.]py[-_.][a-z0-9-]+"
                            if name == "python"
                            else r"\bcom\.salesforce\.multicloudj\b"
                        )
                        if re.search(term, haystack, re.I):
                            url = release["html_url"]
                            hits[(name, url)] = dict(
                                project=name,
                                repository="/".join(urlsplit(url).path.split("/")[1:3]),
                                source=url,
                                path="",
                                blob_sha="",
                                decision="needs_review",
                            )
                elif kind.startswith("search_"):
                    for hit in candidates(json.loads(raw), kind, name):
                        hits[(name, hit["source"])] = hit
            except (KeyError, ValueError, AttributeError, TypeError):
                status = "schema_error"
        health.append({**r, "status": status})
    for pkg in packages.values():
        if (
            pkg["published"]
            and pkg["published"] >= end.isoformat()
            and pkg["coverage"] == "unknown"
        ):
            pkg["coverage"] = "pre-publication"
    rows = {
        k: []
        for k in [
            "scarf-events",
            "scarf-companies",
            "runtime",
            "confirmations",
            "reviews",
        ]
    }
    for imp in sorted(m["imports"], key=lambda x: (x["imported"], x["source_sha256"])):
        if imp["kind"] == "scarf-companies":
            rows["scarf-companies"] = []
        for row in unpack(imp["rows"]):
            rows[imp["kind"]].append({**row, "evidence_sha256": imp["source_sha256"]})

    def events(kind):
        unique = {}
        for row in rows[kind]:
            if start.isoformat() <= row["time"][:10] < end.isoformat():
                key = row["id"]
                prev = unique.get(key)
                if prev and any(
                    prev[k] != v for k, v in row.items() if k != "evidence_sha256"
                ):
                    raise ValueError("Conflicting records for one provider event ID")
                unique[key] = row
        return list(unique.values())

    java = events("scarf-events")
    runtime = events("runtime")
    reviews = {}
    for row in rows["reviews"]:
        reviews[(row["project"], row["repository"])] = row
    for hit in hits.values():
        review = reviews.get((hit["project"], hit["repository"].lower()))
        if review and (
            review["decision"] == "rejected"
            or (
                review["path"] == hit["path"]
                and "/blob/" + review["revision"] + "/" in hit["source"]
            )
        ):
            hit["decision"] = review["decision"]
            hit["review_reference"] = review["evidence_sha256"]
    confirmations = rows["confirmations"]
    projects = {}
    for sdk in ["python", "java"]:
        confirmed = {
            r["domain"]
            for r in confirmations
            if r["project"] == sdk
            and r["review"] == "verified"
            and r["relationship"] == "independent"
            and r["domain"] != "salesforce.com"
            and not r["domain"].endswith(".salesforce.com")
            and start.isoformat() <= r["observed"] < end.isoformat()
        }
        accepted = {
            r["repository"]
            for r in reviews.values()
            if r["project"] == sdk
            and r["decision"] == "accepted"
            and start.isoformat() <= r["observed"] < end.isoformat()
        }
        projects[sdk] = dict(
            distinct_people=None,
            paying_clients=None,
            total_external_organizations=None,
            independently_confirmed_domains_in_period=len(confirmed) or None,
            verified_repositories_observed_in_period=len(accepted) or None,
        )
    projects["java"]["imported_package_events"] = len(java) or None
    projects["java"]["observed_attributed_domains"] = (
        len({r["domain"] for r in java if r["domain"]}) or None
    )
    projects["python"]["imported_success_events"] = len(runtime) or None
    history = []
    for h in m["history"]:
        base = unpack(h["files"]["baseline/historical_baseline.json"])
        history.append(
            dict(
                research_date=base["research_date_local"],
                archive_sha256=h["archive_sha256"],
                java=base["java"],
                python=base["python"],
            )
        )
    result = dict(
        schema=1,
        method=m["method"],
        month=month,
        start=start.isoformat(),
        end=end.isoformat(),
        projects=projects,
        packages=sorted(packages.values(), key=lambda p: p["distribution"]),
        candidates=sorted(hits.values(), key=lambda x: (x["project"], x["source"])),
        reviews=list(reviews.values()),
        scarf_events=java,
        workspace_rollups=rows["scarf-companies"],
        confirmations=confirmations,
        runtime=runtime,
        history=history,
        health=health,
    )
    if m["method"] == "monthly-evidence-v2":
        result.update(enrich(root, result))
    return result

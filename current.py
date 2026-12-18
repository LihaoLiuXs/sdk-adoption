"""Collect dated public discovery evidence for MultiCloud-Py."""

import datetime as dt
import json
import os
import subprocess
import time
from urllib.parse import urlencode

from archive import UTC, now
from collect import REPO, associated, fetch, package_candidates
from public_sources import NAME, clickpy

MODULES = (
    "multicloud.blob.blob_client",
    "multicloud.docstore.docstore_client",
    "multicloud.sts.sts_client",
    "multicloud.pubsub.pubsub_client",
    "multicloud.iam.iam_client",
    "multicloud.aws_common",
    "multicloud.gcp_common",
    "multicloud.common",
)
CODE_PROJECTION = """{total_count,incomplete_results,items:[
  .items[] | select(.repository.private == false) |
  {repository:.repository.full_name,path,blob:.sha,url:.html_url}]}"""
ISSUE_PROJECTION = """{total_count,incomplete_results,items:[
  .items[] | {url:.html_url,title}]}"""


def github_search(kind, query):
    items = []
    result = dict(source="github_" + kind, query=query, checked=now(), items=items)
    for page in range(1, 11):
        params = urlencode({"q": query, "per_page": 100, "page": page})
        projection = CODE_PROJECTION if kind == "code" else ISSUE_PROJECTION
        try:
            cmd = [
                "gh",
                "api",
                "--hostname",
                "github.com",
                "search/" + kind + "?" + params,
                "--jq",
                projection,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=35,
                env={**os.environ, "GH_PROMPT_DISABLED": "1"},
            )
            if proc.returncode:
                result["status"] = "partial" if items else "unavailable"
                if "rate limit" in proc.stderr.lower():
                    result["reason"] = "rate limit"
                return result
            body = json.loads(proc.stdout)
            items.extend(body["items"])
            if body["incomplete_results"]:
                result["status"] = "partial"
                return result
            if page * 100 >= body["total_count"]:
                result["status"] = "available"
                return result
            time.sleep(6.2)
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            result["status"] = "partial" if items else "unavailable"
            return result
    result["status"] = "partial"
    return result


def release_candidates(get, names, start, checked):
    """Chunk the bounded metadata query so one failed month is visible."""
    if not names:
        return []
    targets = ", ".join("'" + name + "'" for name in names if NAME.fullmatch(name))
    rows = []
    day = start
    while day <= checked.date():
        next_month = (day.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        stop = min(dt.datetime.combine(next_month, dt.time(), UTC), checked)
        sql = f"""SELECT DISTINCT name, version, requirement FROM pypi.projects
ARRAY JOIN requires_dist AS requirement
PREWHERE upload_time >= '{day}' AND upload_time < '{stop:%Y-%m-%d %H:%M:%S}'
WHERE replaceRegexpAll(lower(extract(trimLeft(requirement),'^([A-Za-z0-9_.-]+)')),'[-_.]+','-') IN ({targets})
AND replaceRegexpAll(lower(name),'[-_.]+','-') NOT IN ({targets})
ORDER BY name,version,requirement LIMIT 251"""
        query = clickpy(sql, 7_000_000_000)
        data = get(query, "clickpy_current", day.isoformat())
        matches = data.get("data") if isinstance(data, dict) else None
        status = "available" if isinstance(matches, list) else "unavailable"
        if matches and len(matches) > 250:
            status = "partial"
        rows.append(
            dict(
                source="pypi_release_metadata",
                start=day.isoformat(),
                until=stop.isoformat(),
                url=query,
                status=status,
                items=(matches or [])[:250],
            )
        )
        day = next_month
    return rows


def discover(root):
    checked = dt.datetime.now(UTC).replace(microsecond=0)
    start = checked.date() - dt.timedelta(days=89)
    receipts = []

    def get(url, kind, subject, gh=False):
        return fetch(root, receipts, url, kind, subject, gh)

    candidates = package_candidates(get, receipts)
    names = []
    for name in sorted(candidates):
        data = get(f"https://pypi.org/pypi/{name}/json", "metadata", name)
        if data:
            try:
                verified = associated(data["info"], name)
            except (KeyError, TypeError, AttributeError, ValueError):
                verified = False
            if verified:
                names.append(name)
            else:
                receipts[-1] = {**receipts[-1], "status": "unverified_package"}
    sources = release_candidates(get, names, start, checked)
    if not names:
        sources.append(
            dict(source="pypi_release_metadata", status="unavailable", items=[])
        )
    control = github_search(
        "code", f'"multicloud-py-blob-aws" repo:{REPO} filename:pyproject.toml'
    )
    control["source"] = "github_positive_control"
    if not any(i["repository"].lower() == REPO for i in control["items"]):
        control["status"] = "unavailable"
    sources.append(control)
    for term in [*names, *MODULES]:
        time.sleep(6.2)
        query = f'"{term}"' if term in names else f'"{term}" extension:py'
        sources.append(github_search("code", query))
    for term in [REPO, "multicloud-py-blob-aws", "multicloud-py-docstore-aws"]:
        sources.append(
            github_search("issues", f'"{term}" is:public in:title,body,comments')
        )
    return dict(
        method="current-public-evidence-v1",
        started=checked.isoformat(),
        checked=now(),
        window_start=start.isoformat(),
        names=names,
        receipts=receipts,
        sources=sources,
    )

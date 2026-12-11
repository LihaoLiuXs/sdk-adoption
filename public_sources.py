"""Read-only public evidence from ClickPy, PyPIStats and the deps.dev graph."""

from datetime import date
import re
from urllib.parse import quote, urlencode

from archive import boundaries

JAVA = (
    "blob-client",
    "docstore-client",
    "pubsub-client",
    "sts-client",
    "multicloudj-common",
)
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def clickpy(sql, byte_limit=1_000_000_000):
    params = dict(
        user="demo",
        query=sql + " FORMAT JSON",
        max_execution_time=12,
        max_bytes_to_read=byte_limit,
        max_threads=2,
        read_overflow_mode="throw",
    )
    return "https://sql-clickhouse.clickhouse.com/?" + urlencode(params)


def public_evidence(get, verified, months):
    get(
        "https://pypistats.org/api/packages/__all__/overall?mirrors=false",
        "pypistats_calendar",
        "python",
    )
    names = sorted(
        n for n in verified if n.startswith("multicloud-py-") and NAME.fullmatch(n)
    )
    if names:
        targets = ", ".join("'" + n + "'" for n in names)
        for month in months:
            start, end = boundaries(month)
            volumes = f"""SELECT project,version,sum(count) AS downloads,uniqExact(date) AS active_days, sumMap(map(toString(installer),count)) AS by_installer
FROM pypi.pypi_downloads_per_day_by_version_by_installer_by_type
WHERE project IN ({targets}) AND date >= '{start}' AND date < '{end}'
GROUP BY project,version ORDER BY project,version"""
            get(clickpy(volumes), "clickpy_versions", month)
        # Scan metadata once for the whole requested interval. Only return package names.
        start = boundaries(min(months))[0]
        end = boundaries(max(months))[1]
        declarations = f"""SELECT toString(toStartOfMonth(upload_time)) AS period,name,version,arrayJoin(arrayFilter(pkg -> pkg IN ({targets}),
arrayMap(req -> replaceRegexpAll(lower(extract(trimLeft(req),'^([A-Za-z0-9_.-]+)')),'[-_.]+','-'),requires_dist))) AS dependency
FROM pypi.projects PREWHERE upload_time >= '{start}' AND upload_time < '{end}'
WHERE replaceRegexpAll(lower(name),'[-_.]+','-') NOT IN ({targets})
GROUP BY period,name,version,dependency ORDER BY period,name,version,dependency LIMIT 251 BY period"""
        get(
            clickpy(declarations, 7_000_000_000),
            "clickpy_declarations",
            ",".join(sorted(months)),
        )

    def dependents(system, name, version):
        key = f"{system}/{name}/{version}"
        base = f"https://api.deps.dev/v3alpha/systems/{system}/packages/{quote(name, safe=':')}"
        get(
            f"{base}/versions/{quote(version, safe='')}:dependents",
            "dependent_counts",
            key,
        )

    for name in names:
        version = verified[name]
        if isinstance(version, str) and version:
            dependents("pypi", name, version)
    for artifact in JAVA:
        name = "com.salesforce.multicloudj:" + artifact
        package = get(
            f"https://api.deps.dev/v3alpha/systems/maven/packages/{name}",
            "index_versions",
            name,
        )
        if isinstance(package, dict):
            for row in package.get("versions", []):
                key = row.get("versionKey", {})
                version = key.get("version")
                if (
                    key.get("name") == name
                    and version
                    and (row.get("isDefault") or version == "0.4.0")
                ):
                    dependents("maven", name, version)


def calendar_days(data):
    if data.get("type") != "overall_downloads" or data.get("package") != "__all__":
        raise ValueError("Unexpected registry calendar")
    result = set()
    for row in data["data"]:
        if row["category"] != "without_mirrors":
            continue
        day = date.fromisoformat(row["date"])
        if type(row["downloads"]) is not int or row["downloads"] <= 0 or day in result:
            raise ValueError("Invalid registry calendar")
        result.add(day)
    return result


def qualify_period(package, checked, start, end):
    if (
        package.get("coverage") in {"stale", "pre-publication"}
        or not package.get("published")
        or package["published"] > start.isoformat()
        or not package.get("fetched")
        or not checked
    ):
        return
    fetched, days = checked
    if fetched[:10] != package["fetched"][:10] or fetched[:10] <= end.isoformat():
        return
    covered = sum(start <= day < end for day in days)
    package["registry_days"] = covered
    if covered == package["expected_days"]:
        package["coverage"] = "complete"
        package["observed_downloads"] = package["observed_downloads"] or 0


def graph_counts(data):
    keys = ("dependentCount", "directDependentCount", "indirectDependentCount")
    if any(type(data.get(k)) is not int or data[k] < 0 for k in keys):
        raise ValueError("Missing package graph counts")
    return {k: data[k] for k in keys}


def click_rows(kind, data, valid_names, month):
    rows = data["data"]
    if (
        not isinstance(rows, list)
        or data.get("rows") != len(rows)
        or data.get("exception")
    ):
        raise ValueError("Incomplete ClickPy result")
    result = []
    seen = set()
    for row in rows:
        if kind == "clickpy_versions":
            name = row["project"]
            if name not in valid_names:
                raise ValueError("Unexpected distribution")
            downloads = int(str(row["downloads"]))
            days = int(str(row["active_days"]))
            start, end = boundaries(month)
            if downloads < days or not 0 < days <= (end - start).days:
                raise ValueError("Invalid version volume")
            item = dict(
                distribution=name,
                version=row["version"],
                downloads=downloads,
                active_days=days,
            )
            installers = {
                label: int(str(n)) for label, n in row["by_installer"].items()
            }
            if (
                any(n < 0 for n in installers.values())
                or sum(installers.values()) != downloads
            ):
                raise ValueError("Installer totals differ from version count")
            item["by_installer"] = installers
            key = (name, row["version"])
        else:
            period = date.fromisoformat(row["period"])
            if period.day != 1:
                raise ValueError("Invalid release interval")
            if period.strftime("%Y-%m") != month:
                continue
            if row["dependency"] not in valid_names:
                raise ValueError("Unexpected requirement")
            item = {k: row[k] for k in ("name", "version", "dependency")}
            key = tuple(item.values())
        if key in seen:
            raise ValueError("Duplicate result")
        seen.add(key)
        result.append(item)
    return result


def enrich(root, metrics):
    """Apply v2 evidence rules only to receipts collected under the new method."""
    import json
    from archive import contents

    start, end = boundaries(metrics["month"])
    verified = {p["distribution"] for p in metrics["packages"] if p["published"]}
    calendar = None
    volumes = {"status": "not_collected", "rows": []}
    declarations = {"status": "not_collected", "rows": []}
    graph = []
    for receipt in metrics["health"]:
        kind = receipt["kind"]
        if kind not in {
            "pypistats_calendar",
            "dependent_counts",
            "clickpy_versions",
            "clickpy_declarations",
        }:
            continue
        if kind.startswith("clickpy_") and metrics["month"] not in receipt[
            "subject"
        ].split(","):
            continue
        result = dict(
            status=receipt["status"],
            fetched=receipt["fetched"],
            evidence=receipt.get("sha256"),
        )
        if kind.startswith("clickpy_"):
            result["rows"] = []
            if kind == "clickpy_versions":
                volumes = result
            else:
                declarations = result
        if kind == "dependent_counts":
            system, name, version = receipt["subject"].split("/", 2)
            result.update(system=system, package=name, version=version)
            graph.append(result)
        if result["status"] != "available" or not result["evidence"]:
            continue
        raw = contents(root, result["evidence"])
        try:
            data = json.loads(raw)
            if kind == "pypistats_calendar":
                calendar = (receipt["fetched"], calendar_days(data))
            elif kind == "dependent_counts":
                result.update(graph_counts(data))
            else:
                result["rows"] = click_rows(kind, data, verified, metrics["month"])
                if kind == "clickpy_declarations" and len(result["rows"]) > 250:
                    result.update(status="partial", rows=result["rows"][:250])
        except (KeyError, TypeError, AttributeError, ValueError):
            result["status"] = "schema_error"
        receipt["status"] = result["status"]
    for package in metrics["packages"]:
        qualify_period(package, calendar, start, end)
    return dict(
        version_downloads=volumes,
        release_declarations=declarations,
        package_dependents=graph,
    )

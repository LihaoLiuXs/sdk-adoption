"""Offline report. All evidence strings are escaped, with no remote assets."""

import csv
import datetime as dt
from html import escape
import io
from collections import Counter

from archive import atomic, digest, encode, read, save

CSS = """
:root{color-scheme:light;--ink:#183832;--sub:#49655f;--paper:#f8f7f1;--line:#c8d4cc;--green:#277360}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:var(--paper);font:16px/1.55 'DM Sans',system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:32px clamp(18px,5vw,64px) 70px}
header,footer,.top{display:flex;gap:16px;justify-content:space-between;align-items:baseline;flex-wrap:wrap}
header{border-bottom:1px solid var(--ink);padding-bottom:10px}a{color:#185f50;text-underline-offset:3px}
h1,h2,.figure{font-family:'Instrument Serif',Georgia,serif;font-weight:normal;line-height:1.08}
h1{font-size:clamp(40px,7vw,84px);margin:27px 0 10px;letter-spacing:-.045em}
h2{font-size:32px;margin:34px 0 14px}h3{font-size:18px;margin:0 0 12px}
p{max-width:78ch;margin:8px 0 16px}.sub,small{color:var(--sub)}.cards{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:24px 0}
article{background:#e5eee6;padding:22px 24px;border-top:4px solid var(--green)}article+article{background:#efeadd;border-color:#8e714e}
.figure{font-size:48px;margin-right:8px}article p{font-size:14px}dl{margin:12px 0 0}dl div{display:flex;justify-content:space-between;gap:12px;border-top:1px solid #bccac0;padding:5px 0}dd{margin:0;font-weight:600}
.plot{max-width:880px}.row{display:grid;grid-template-columns:minmax(120px,1.2fr) 2fr 64px;gap:10px;align-items:center;margin:7px 0}.bar{height:13px;background:#e2e9e1}.bar i{display:block;height:100%;background:var(--green)}
.num{text-align:right;font-variant-numeric:tabular-nums}details{margin:16px 0;border-top:1px solid var(--line);padding:10px 0}summary{cursor:pointer;font-weight:650}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:8px 9px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--sub)}
footer{margin-top:38px;border-top:1px solid var(--line);padding-top:14px}a:focus-visible,summary:focus-visible{outline:3px solid #ae5800}
@media(max-width:640px){.cards{grid-template-columns:1fr}.row{grid-template-columns:minmax(110px,1.5fr) 1fr 40px;font-size:13px}main{padding-top:16px}}
"""


def e(v):
    return escape("Unknown" if v is None else str(v), quote=True)


def table(headers, rows):
    head = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{e(v)}</td>" for v in r) + "</tr>" for r in rows
    )
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def details(title, html):
    return f"<details><summary>{e(title)}</summary>{html}</details>"


def chart(packages):
    items = sorted(
        (p for p in packages if p["observed_downloads"] is not None),
        key=lambda p: -p["observed_downloads"],
    )[:8]
    rows = []
    for p in items:
        value = p["observed_downloads"]
        width = 100 * value / max(1, items[0]["observed_downloads"])
        rows.append(
            f'<div class="row"><span>{e(p["distribution"].removeprefix("multicloud-py-"))}</span>'
            f'<div class="bar"><i style="width:{width:.1f}%"></i></div><b class="num">{value:,}</b></div>'
        )
    return '<div class="plot">' + "".join(rows) + "</div>"


def page(title, content):
    return (
        f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(title)} · SDK adoption</title><style>{CSS}</style><main>{content}</main></html>"
    ).encode()


def render(d):
    packages = d["packages"]
    observed = [p for p in packages if p["observed_downloads"] is not None]
    volume = sum(p["observed_downloads"] for p in observed) if observed else None
    title = dt.date.fromisoformat(d["start"]).strftime("%B %Y")
    fetched = max((r.get("fetched", "") for r in d["health"]), default="")
    collected = (
        f" · Sources checked {e(fetched[:10])} UTC"
        if fetched
        else " · Offline evidence only"
    )
    s = [
        '<header><b>SDK adoption</b><a href="../../../index.html">Reporting periods</a></header>',
        f'<h1>{title}</h1><p class="sub">Private report · UTC calendar month{collected}</p><div class="cards">',
    ]
    for sdk, name, main, unit in [
        ("python", "MultiCloud-Py", volume, "observed package downloads"),
        (
            "java",
            "MultiCloudJ",
            d["projects"]["java"]["imported_package_events"],
            "imported Maven package events",
        ),
    ]:
        p = d["projects"][sdk]
        s.append(
            f'<article><h3>{name}</h3><span class="figure">{format(main, ",") if main is not None else "Unknown"}</span> {unit}'
        )
        if sdk == "python":
            s.append(
                f"<p>Download evidence for {len(observed)} of {len(packages)} distributions. Dependencies, CI and repeat downloads are included.</p>"
            )
            if packages and all(pkg.get("change") is not None for pkg in packages):
                change = sum(pkg["change"] for pkg in packages)
                prior = volume - change
                if prior > 0:
                    s.append(
                        f"<p><strong>{change / prior:+.1%}</strong> from the previous UTC month ({prior:,} downloads).</p>"
                    )
        else:
            s.append(
                "<p>Monthly activity requires an authorized export from the Maven publisher workspace.</p>"
            )
        s.append("<dl>")
        for label, key in [
            ("Distinct people", "distinct_people"),
            ("Confirmed external domains", "independently_confirmed_domains_in_period"),
            (
                "Verified downstream repositories",
                "verified_repositories_observed_in_period",
            ),
        ]:
            s.append(f"<div><dt>{label}</dt><dd>{e(p[key])}</dd></div>")
        s.append("</dl></article>")
    s.append(
        "</div><h2>Python downloads by distribution</h2><p>Largest observed counts, excluding known mirrors. Missing dates have unknown volume.</p>"
    )
    if "version_downloads" in d:
        s[-1] = (
            "</div><h2>Python downloads by distribution</h2><p>PyPIStats counts qualifying downloads after excluding known mirrors. A day without a package row counts as zero in this source when the verified calendar covers the period.</p>"
        )
        complete = sum(p["coverage"] == "complete" for p in packages)
        s.append(
            f"<p>{complete} of {len(packages)} distributions have complete source coverage for the month.</p>"
        )
    s.append(chart(packages))
    s.append(
        details(
            "All distributions and month-over-month changes",
            table(
                [
                    "Distribution",
                    "Downloads observed",
                    "Days reported",
                    "Coverage",
                    "Change in downloads¹",
                ],
                [
                    [
                        p["distribution"],
                        p["observed_downloads"],
                        f"{p['reported_days']}/{p['expected_days']}",
                        p["coverage"],
                        p.get("change"),
                    ]
                    for p in packages
                ],
            )
            + "<p><small>¹ Change requires complete coverage in both months under the same method.</small></p>",
        )
    )
    if "version_downloads" in d:
        v = d["version_downloads"]
        s.append("<h2>Downloads by SDK version</h2>")
        if v["status"] == "available" and v["rows"]:
            count = sum(r["downloads"] for r in v["rows"])
            s.append(
                f"<p>ClickPy recorded {count:,} download events across the listed distributions and versions. This series includes all installer categories in its replica. The PyPIStats chart above excludes known mirrors. The series overlap.</p>"
            )
            installers = Counter()
            for row in v["rows"]:
                installers.update(row["by_installer"])
            s.append(
                table(
                    ["Reported installer", "Download events"],
                    [
                        [name or "Unspecified", count]
                        for name, count in installers.most_common()
                    ],
                )
            )
            s.append(
                details(
                    "Distribution and version breakdown",
                    table(
                        ["Distribution", "Version", "Download events", "Active days"],
                        [
                            [
                                r["distribution"],
                                r["version"],
                                r["downloads"],
                                r["active_days"],
                            ]
                            for r in v["rows"]
                        ],
                    ),
                )
            )
            s.append('<a href="versions.csv">Download version counts</a>')
        else:
            s.append(
                f"<p>ClickPy version volume is unknown. Source status: {e(v['status'])}.</p>"
            )
        found = d["release_declarations"]
        s.append("<h2>Published dependency declarations</h2>")
        if found["status"] in {"available", "partial"}:
            s.append(
                f"<p>{len(found['rows'])} matching release requirements in the checked ClickPy metadata for this month. The search covers files uploaded to PyPI and excludes the verified SDK distributions. An optional extra can declare a dependency.</p>"
            )
            if found["rows"]:
                s.append(
                    table(
                        ["Package", "Version", "Declares"],
                        [
                            [r["name"], r["version"], r["dependency"]]
                            for r in found["rows"]
                        ],
                    )
                )
        else:
            s.append(f"<p>Coverage unknown. Source status: {e(found['status'])}.</p>")
        s.append(
            details(
                "Current public dependency graph",
                "<p>deps.dev counts distinct published packages depending on a selected version as of collection. SDK siblings can be included. Versions overlap and a missing graph has unknown counts.</p>"
                + table(
                    [
                        "Registry",
                        "Package",
                        "Version",
                        "Direct packages",
                        "Indirect packages",
                        "Distinct packages",
                        "Source status",
                    ],
                    [
                        [
                            r["system"],
                            r["package"],
                            r["version"],
                            r.get("directDependentCount"),
                            r.get("indirectDependentCount"),
                            r.get("dependentCount"),
                            r["status"],
                        ]
                        for r in d["package_dependents"]
                    ],
                ),
            )
        )
    for h in d["history"]:
        j = h["java"]
        s.append(
            "<h2>Historical Maven attribution</h2>"
            + f"<p>Manual screenshot transcription reviewed {e(h['research_date'])}. The display covered “Last 3 months.” Exact dates are unknown. Cohorts overlap.</p>"
        )
        cols = [
            "name",
            "total",
            "investigation",
            "experimentation",
            "ongoing_usage",
            "inactive",
            "visible",
            "locked",
        ]
        s.append(
            table(
                [
                    "Cohort",
                    "Records",
                    "Investigation",
                    "Experimentation",
                    "Ongoing usage",
                    "Inactive",
                    "Visible",
                    "Locked",
                ],
                [[r[c] for c in cols] for r in j["cohorts"]],
            )
        )
        named = [
            [
                r["organization"],
                r["domain"],
                r["last_seen_displayed"],
                "provider attribution",
                r["provider_stage"],
            ]
            for r in j["named_non_employer_domain_rows"]
        ]
        named += [
            [
                r["name"],
                r["domain"],
                r.get("last_seen"),
                r["classification"],
                "see original",
            ]
            for r in j["flagged_rows"]
        ]
        s.append(
            details(
                "Historical identities and review flags",
                table(
                    ["Name", "Domain", "Last observed", "Review", "Provider stage"],
                    named,
                )
                + "<p>Confidential use only. Network attribution can identify shared infrastructure. A stage records inferred activity. Deployment and payment status are unknown.</p>",
            )
        )
        py = h["python"]
        s.append(
            details(
                "Historical Python download observations",
                f"<p>{e(py['download_window_start_inclusive_utc'])} through {e(py['download_window_end_exclusive_utc'])} (exclusive).</p>"
                + table(
                    ["Distribution", "Returned days", "Observed downloads"],
                    [
                        [
                            r["distribution"],
                            r["returned_daily_rows"],
                            r["download_events_in_returned_without_mirrors_rows"],
                        ]
                        for r in py["distribution_observations"]
                    ],
                ),
            )
        )
    s.append("<h2>Downstream evidence</h2>")
    s.append(
        f"<p>{len(d['candidates'])} public search hits across both SDKs at collection time. A search hit enters review before it can support a usage claim.</p>"
    )
    if d["reviews"]:
        s.append(
            table(
                ["SDK", "Repository", "Decision", "Reason"],
                [
                    [r[k] for k in ("project", "repository", "decision", "rationale")]
                    for r in d["reviews"]
                ],
            )
        )
    for key, caption, cols in [
        (
            "confirmations",
            "Voluntary confirmations",
            [
                "project",
                "organization",
                "domain",
                "environment",
                "observed",
                "review",
                "public_naming",
            ],
        ),
        (
            "scarf_events",
            "Java package activity",
            [
                "time",
                "package",
                "version",
                "organization",
                "domain",
                "review",
                "confidence",
            ],
        ),
        (
            "workspace_rollups",
            "Workspace snapshots with unverified artifact scope",
            ["company_name", "company_domain", "stage", "last_seen"],
        ),
    ]:
        if d[key]:
            s.append(
                details(caption, table(cols, [[r[k] for k in cols] for r in d[key]]))
            )
    s.append("<h2>Source coverage</h2>")
    s.append(
        table(
            ["Private source", "Coverage", "How to add evidence"],
            [
                [
                    "Maven publisher events",
                    "Imported subset" if d["scarf_events"] else "Unknown",
                    "Import a scoped export from the existing publisher workspace.",
                ],
                [
                    "First-party confirmation",
                    "Supplied records" if d["confirmations"] else "Unknown",
                    "Import a dated, verified confirmation with confidential-use permission.",
                ],
                [
                    "Python runtime",
                    "Imported subset" if d["runtime"] else "Unknown",
                    "Requires a separately authorized source of successful operation events.",
                ],
            ],
        )
    )
    health = Counter((r["kind"], r["status"]) for r in d["health"])
    s.append(
        table(
            ["Source", "Result", "Requests"],
            [[kind, status, n] for (kind, status), n in sorted(health.items())],
        )
    )
    s.append(
        "<p>Full monthly Java coverage needs a publisher export. Public Python downloads include internal traffic. Confirmed organizations require dated first-party evidence. Paying customers and individual users remain unknown.</p>"
    )
    s.append(
        '<footer><span>Download evidence</span><span><a href="downloads.csv">Distributions</a> · <a href="candidates.csv">Search hits</a> · <a href="metrics.json">Metrics</a> · <a href="manifest.json">Manifest</a></span></footer>'
    )
    return page(title, "".join(s))


def csv_data(rows, cols):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(cols)
    for row in rows:
        values = []
        for col in cols:
            v = row.get(col)
            values.append(
                "'" + v
                if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                else v
            )
        writer.writerow(values)
    return out.getvalue().encode()


def write_report(root, d, m):
    month = d["month"]
    folder = root / "reports" / month
    key = digest(encode({"metrics": d, "manifest": m}))[:20]
    dest = folder / key
    for name, obj in [("metrics.json", d), ("manifest.json", m)]:
        save(dest / name, obj)
    atomic(
        dest / "downloads.csv",
        csv_data(
            d["packages"],
            [
                "distribution",
                "observed_downloads",
                "reported_days",
                "expected_days",
                "active_days",
                "coverage",
                "change",
                "evidence",
            ],
        ),
    )
    atomic(
        dest / "candidates.csv",
        csv_data(
            d["candidates"],
            [
                "project",
                "repository",
                "source",
                "path",
                "blob_sha",
                "decision",
                "review_reference",
            ],
        ),
    )
    if "version_downloads" in d:
        atomic(
            dest / "versions.csv",
            csv_data(
                d["version_downloads"]["rows"],
                ["distribution", "version", "downloads", "active_days"],
            ),
        )
    atomic(dest / "index.html", render(d))
    save(folder / "latest.json", {"revision": key})
    months = sorted((root / "reports").glob("????-??/latest.json"), reverse=True)
    links = []
    for file in months:
        label = file.parent.name
        rev = read(file)["revision"]
        links.append(
            f'<li><a href="reports/{label}/{rev}/index.html">{e(label)}</a></li>'
        )
    atomic(
        root / "index.html",
        page(
            "Reporting periods",
            "<h1>Reporting periods</h1><p>Private SDK adoption reports by UTC calendar month.</p><ul>"
            + "".join(links)
            + "</ul>",
        ),
    )
    return dest

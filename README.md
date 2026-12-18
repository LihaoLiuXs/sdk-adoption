# SDK adoption

A local command-line tool for investigating use of [MultiCloud-Py](https://github.com/salesforce/multicloud-py) and [MultiCloudJ](https://github.com/salesforce/multicloudj). It writes an offline HTML dashboard, per-distribution download and discovery CSVs, JSON metrics and a frozen input manifest. The source code is public. Each operator keeps their own evidence archive.

## How to get the data

| Question | Source and procedure | What the result establishes |
| --- | --- | --- |
| How often are the Python packages downloaded? | Read distribution names from the upstream package definitions. Verify the canonical GitHub link in PyPI metadata. Fetch the daily PyPIStats series for each distribution and select `without_mirrors`. | Download events by distribution and day. Shared dependencies, repeat installs, automated jobs and internal traffic can all contribute. The registry-wide daily series identifies days processed by this source. |
| Where does the Java company dashboard come from? | An authorized namespace member opens Maven Central → Publisher Insights and selects the enrolled namespace. For company details, open its associated Scarf workspace → Companies, disable Sample Insights, filter **Artifact name starts with** `com.salesforce.multicloudj`, and record the interval, collection date and identity visibility. Use existing authorized exports. | Maven Central supplies distribution activity to Scarf through its native integration. Scarf estimates organizations and assigns stages. A shared network or cloud host can account for an attribution. A product license, a GitHub account or a personal Scarf account does not convey access to a publisher's workspace. |
| Which repositories depend on an SDK? | Search public repository descriptions/READMEs and issue or PR discussions, then probe public candidate repositories for code and releases. Inspect a manifest or resolved lockfile at a commit and review repository ownership. | A verified declaration establishes code-level use at that revision. Release discussion, forks, tutorials and stars provide leads. Record the reason for accepting or rejecting each one. |
| Who actually uses it in production? | Import an existing first-party confirmation with its scope, observation date, verification state and naming permissions. | The confirmation supports the use it describes. A historical observation needs fresh evidence to establish continued use. |
| How many people use it? | Neither registry observes a unique human at runtime. Company matching can group several networks or attribute shared infrastructure. | The dashboard leaves the distinct-person and paying-client metrics unknown. |

The Maven integration needs no SDK changes. Scarf groups native Maven sources by organization, connection type, location and user agent. Maven Central does not send raw download IPs to Scarf. Typical ingestion lag is about one week. Sonatype documents three months of basic insights for enrolled namespaces. Detailed identity visibility, export access and history depend on the publisher's plan. Confirm the current entitlement before requesting an export that may consume credits. [Publisher Insights](https://central.sonatype.org/publish/publish-portal-insights/) · [Scarf Maven integration](https://docs.scarf.sh/package-registry-integrations-maven-central/) · [Funnel stages](https://docs.scarf.sh/funnel-stages/) · [Export fields and duplicates](https://docs.scarf.sh/data-export/)

PyPIStats refreshes daily and retains rolling data for 180 days. It exposes package totals without downloaded-version detail. The current release shown by PyPI metadata has its own publication date. The optional BigQuery command below can break downloads down by package version. [PyPI JSON metadata](https://docs.pypi.org/api/json/) · [PyPIStats API](https://pypistats.org/api/) · [PyPI download tables](https://docs.pypi.org/api/bigquery/)

## Run it

Requires Python 3.11 or later on macOS or Linux. Runtime dependencies are in the standard library. An authenticated GitHub CLI enables public code search. Without GitHub access, the seeded registry discovery still runs. No package archives are downloaded.

```sh
git clone https://github.com/LihaoLiuXs/sdk-adoption.git
cd sdk-adoption
python3 adoption.py run
open ~/.local/share/sdk-adoption/index.html       # macOS
```

`run` selects the previous completed UTC calendar month. For a selected month or a bounded backfill:

```sh
python3 adoption.py run --month 2026-11
python3 adoption.py run --month 2026-11 --months 3
python3 -m unittest -v
```

The second command fetches each source once and evaluates November, October and September. Reported days count explicit package rows. Method v2 also fetches the PyPIStats registry calendar. When all days have positive registry totals, the package was published by the start of the month, and a valid package series and calendar were checked on the same UTC date after the period, an omitted package row contributes zero within that source. Incomplete queries, failed package lookups and stale snapshots retain their coverage flags. Earlier v1 reports replay with their original rules. [Aggregation and registry totals](https://github.com/psf/pypistats.org/blob/e1b2b5eb39c654aa98f6f2f06c3524bafe2b582e/pypistats/tasks/pypi.py) · [Overall endpoint](https://github.com/psf/pypistats.org/blob/e1b2b5eb39c654aa98f6f2f06c3524bafe2b582e/pypistats/views/api.py) The tool suppresses a month-over-month change unless both months have complete coverage for that distribution under the same method. Separate distributions, including older package names, retain separate event counts. A missing registry day limits coverage. Public discovery is a snapshot on the collection date, even when displayed alongside a backfilled month.

Set `SDK_ADOPTION_DATA` or pass `--data /private/path` **before** the subcommand to choose a data directory outside the checkout. The HTML works directly from disk without external fonts, scripts or a web server. The period selector links to each month's latest revision.

## Current MultiCloud-Py evidence

Run `python3 adoption.py current` for a live view. The collector checks the verified
distribution family on PyPI, searches public GitHub code for its names and service
imports, searches selected public issues, and queries downstream PyPI release
requirements for the 90 UTC calendar dates ending today. The final day ends at
the start of collection. Allow several minutes for GitHub's code-search quota.
The command prints the private HTML report path. Its report JSON contains the
results and its linked snapshot preserves the queries, returned public file links,
blob IDs and acquisition receipts. A query error or truncation marks the report
incomplete and returns exit code 2. Public indexes have incomplete coverage.

Search matches enter a review queue. Record verified public sources in a JSON
object at `current/ledger.json` under the private data directory, or supply
`--ledger PATH`. The `evidence` array contains one object per supporting source.
Use these fields:

| Field | Content |
| --- | --- |
| organization, domain, relationship | Reviewed organization name, canonical domain, and `internal` or `external` relationship to Salesforce |
| package, kind | Verified distribution and one of `manifest`, `application_import`, `release_notice`, `workload_statement` |
| evidence_url, ownership_url | HTTPS links to the evidence and proof of organizational ownership. Pin code to the source revision. |
| activity_date, observed_date | UTC calendar date of the relevant release, dependency change or workload, and the date the evidence was checked |
| claim, reviewer | Specific fact the source establishes and the reviewer who verified it |

Date an integration by a dependency change or a dated release whose revision
contains it. Verify the environment, author affiliation and date before accepting
a workload statement. Classify a vendor inventory as release inclusion. Store
personal projects, catalogs and leads in the optional `candidate_reviews` array
with `subject`, `url`, `finding`, `observed_date` and `reviewer`. Published notices
and engineering accounts discovered outside the automated indexes enter through
these reviewed inputs. Data collection does not contact adopters.

The dashboard groups accepted records by canonical domain, showing the strongest
claim within the window. No accepted records means zero publicly verified by this
ledger. Private usage and individual users remain unknown. Existing private
monthly confirmations remain in the monthly reports.

Rebuild a current report offline with `python3 adoption.py current --snapshot PATH
--ledger PATH` using the saved snapshot and the corresponding ledger. The current
command can run manually or on a scheduler independently of completed-month reports.

## Private imports and replay

The [import reference](IMPORTS.md) documents the v1 fields. Keep original provider exports and contact details in your approved private store. Import a local CSV (header row) or JSON array. Scarf imports retain only evidence fields and a checksum of the original input. They never request an export or unlock an identity.

```sh
python3 adoption.py import scarf-events /private/path/events.csv
python3 adoption.py import scarf-companies /private/path/workspace-rollup.csv
python3 adoption.py import confirmations /private/path/confirmations.csv
python3 adoption.py import reviews /private/path/reviews.csv
python3 adoption.py import runtime /private/path/authorized-events.json
python3 adoption.py import history /private/path/research-bundle.zip
python3 adoption.py rebuild --month 2026-11
```

`rebuild` uses the last saved public collection and the current private imports. Its output path identifies the report revision. To verify an **existing** revision entirely offline, supply its directory:

```sh
archive_dir="${SDK_ADOPTION_DATA:-$HOME/.local/share/sdk-adoption}"
revision=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["revision"])' "$archive_dir/reports/2026-11/latest.json")
python3 adoption.py replay "$archive_dir/reports/2026-11/$revision"
```

A lock serializes local writers. Immutable, SHA-256-addressed raw evidence and an input manifest support replay. Atomic writes update each month's pointer after the report is complete. Different inputs create a different revision. Successful responses are reused within the UTC day. Repeating a run after interruption resumes using that cache. A failed volume refresh can surface the previous response as stale. Inspect `metrics.json → health` and per-package coverage alongside any headline number.

The GitHub collector bounds requests to three pages per public repository or issue query, then checks code and up to five releases for at most six public repositories per SDK. Code searches inspect one page and flag truncation. Search ranking, tokenization, visibility and indexing limit coverage. Discovery date and evidence date have separate meanings. Reconciled reviews carry forward across monthly runs. [GitHub search limits](https://docs.github.com/en/rest/search/search)

## Monthly schedule on macOS

From the final checkout, generate a LaunchAgent. It uses the current interpreter, source directory and private archive by absolute path. Default is day 10 at 09:00 in the **Mac's local timezone**. A Mac set to America/New_York follows Eastern daylight-saving changes. The report always measures UTC. Override with `schedule --day 12 --hour 8` if needed. The agent revisits the last three completed months. Installation is local and optional.

```sh
agent="$HOME/Library/LaunchAgents/org.sdk-adoption.monthly.plist"
mkdir -p "$HOME/Library/LaunchAgents"
python3 adoption.py schedule "$agent"
plutil -lint "$agent"
launchctl bootstrap "gui/$(id -u)" "$agent"
launchctl print "gui/$(id -u)/org.sdk-adoption.monthly"
```

The agent uses standard system executable paths and the directory containing the installed GitHub CLI. GitHub authentication uses its local credential store. It does not load shell startup files. To remove it, run `launchctl bootout "gui/$(id -u)/org.sdk-adoption.monthly"` and remove the generated plist. Regenerate the file if you move the checkout or interpreter. A sleeping Mac runs the job upon wake. A powered-off Mac can miss it. Run the manual backfill after a missed interval. See [Apple's scheduling guide](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html).

See `monthly.log` and `monthly-error.log` in the data directory. Exit 0 means a report was produced with some available public evidence or an offline operation completed. Individual sources may still have failed. Exit 2 on collection with no successful public requests, or invalid CLI arguments. Other nonzero exits indicate a lock, import or local execution error.

## Additional public sources

ClickPy supplies version-level downloads and reported installer labels from a public replica of the PyPI event dataset. The dashboard and `versions.csv` retain counts per distribution and version. The installer table includes mirrors, browser-labelled traffic and unspecified installers. A label alone cannot establish who downloaded a file or whether it ran. ClickPy and PyPIStats both draw on PyPI events and apply different processing. Keep their totals separate. [ClickPy](https://github.com/ClickHouse/clickpy) · [Python Packaging User Guide](https://packaging.python.org/en/latest/guides/analyzing-pypi-package-downloads/)

A second read-only query checks the selected interval of public package file uploads for exact normalized SDK names in `requires_dist`. It excludes the verified family packages and returns at most 250 release declarations per month for review. An optional or environment-specific requirement also qualifies as a candidate. Private applications, unreleased code and earlier uploads are outside this search. The metadata query scans all requested months together with a 12-second execution limit, two threads and a 7 GB logical read ceiling. A failed or capped search has unknown or partial coverage.

The deps.dev graph shows a current snapshot of direct, indirect and distinct **dependent package** counts for the verified Python distribution versions and five Maven components. For Maven the tool checks the default indexed version and a fixed historical comparison version (0.4.0) where present. SDK siblings can depend on one another. A missing graph remains unknown even if the release exists on Maven Central. Each of these three graph columns has its own meaning, and an individual package can be counted in several versions. [Open Source Insights API](https://docs.deps.dev/api/v3alpha/index.html#GetDependents)

## Optional historical query

For deeper history and package-version counts, use an **already authorized** BigQuery project and an explicit maximum scan budget. This command requires Google's `bq` CLI and defaults to a dry run. Adding `--execute` authorizes the bounded query and writes JSON to stdout. It uses the package list validated in the selected report. This counts all file-download events with its own methodology, including mirror traffic. Keep its results as a separate series.

```sh
python3 query_downloads.py "$archive_dir/reports/2026-11/$revision/metrics.json" \
  --billing-project YOUR_APPROVED_PROJECT --max-bytes 1000000000
```

## Back up and recover

Choose an access-controlled destination. Back up the whole archive between runs, along with the tool revision used to produce it. Preserve provider originals separately. Set the retention period to match your permission to keep the underlying evidence. This tool retains existing revisions until the operator removes them. Avoid committing evidence or hosting the private dashboard on Pages.

```sh
umask 077
tar -C "$archive_dir" -czf /private/backup/sdk-adoption.tar.gz .
mkdir -m 700 /private/restore/sdk-adoption
tar -C /private/restore/sdk-adoption -xzf /private/backup/sdk-adoption.tar.gz
python3 adoption.py --data /private/restore/sdk-adoption replay "/private/restore/sdk-adoption/reports/2026-11/$revision"
```

If further Python evidence is needed, first seek existing voluntary organizational confirmations. A future, separately reviewed SDK release could optionally emit a low-frequency successful-operation signal after explicit opt-in, honor `DO_NOT_TRACK` and `SCARF_NO_ANALYTICS`, and isolate short, bounded delivery from the caller. A project-operated receiver would require consent, retention, hosting and operations. Scarf offers an event receiver and plan-dependent network attribution. Both observe only participating versions. Anonymous events alone cannot identify an organization or reconstruct earlier usage. [Scarf capabilities](https://docs.scarf.sh/sdk-capability-map/) · [Company matching](https://docs.scarf.sh/company-matching/)

MIT licensed. Independent reporting utility.

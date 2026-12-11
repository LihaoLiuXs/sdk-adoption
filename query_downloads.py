"""Optional BigQuery download analysis by package version (requires bq)."""

import argparse
import json
from pathlib import Path
import subprocess

from archive import boundaries, read

SQL = """
SELECT DATE(timestamp) AS day, file.project AS distribution, file.version AS version,
       COUNT(*) AS download_events
FROM `bigquery-public-data.pypi.file_downloads`
WHERE timestamp >= TIMESTAMP(@start) AND timestamp < TIMESTAMP(@end)
  AND REGEXP_REPLACE(LOWER(file.project), r'[-_.]+', '-') IN UNNEST(@packages)
GROUP BY day, distribution, version
ORDER BY day, distribution, version
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "metrics", type=Path, help="Private metrics.json from the target report"
    )
    p.add_argument("--billing-project", required=True)
    p.add_argument("--max-bytes", required=True, type=int)
    p.add_argument(
        "--execute",
        action="store_true",
        help="Authorize a billed run after dry run succeeds",
    )
    a = p.parse_args()
    if a.max_bytes < 1:
        p.error("Set a positive byte limit")
    m = read(a.metrics)
    start, end = boundaries(m["month"])
    names = sorted({r["distribution"] for r in m["packages"] if r["published"]})
    if not names:
        p.error("Report contains no verified package metadata")
    cmd = [
        "bq",
        "--project_id=" + a.billing_project,
        "--location=US",
        "query",
        "--use_legacy_sql=false",
        "--format=json",
        "--max_rows=100000",
        "--maximum_bytes_billed=" + str(a.max_bytes),
        "--parameter=start:DATE:" + str(start),
        "--parameter=end:DATE:" + str(end),
        "--parameter=packages:ARRAY<STRING>:" + json.dumps(names),
    ]
    # Keep dry-run diagnostics out of machine-readable aggregate output.
    import sys

    subprocess.run([*cmd, "--dry_run", SQL], check=True, stdout=sys.stderr)
    if a.execute:
        subprocess.run([*cmd, SQL], check=True)


if __name__ == "__main__":
    main()

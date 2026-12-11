import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from adoption import manifest, report
from archive import blob, boundaries, contents, digest, encode, previous, save
from collect import associated, normalized
from dashboard import write_report
from imports import import_file, normalize


class Evidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.month = "2024-02"
        self.pkg = "multicloud-py-common"

    def insert(self, kind, rows):
        f = self.root / "sample.json"
        save(f, rows)
        import_file(self.root, kind, f)

    def measured(self, req=()):
        return report(self.root, manifest(self.root, list(req)), self.month)

    def download(self, rows):
        obj = dict(package=self.pkg, type="overall_downloads", data=rows)
        return dict(
            kind="downloads",
            subject=self.pkg,
            status="available",
            url="https://pypistats.org/test",
            fetched="2024-03-10T00:00:00Z",
            sha256=blob(self.root, encode(obj)),
        )

    def row(self, day, n):
        return dict(category="without_mirrors", date=day, downloads=n)

    def test_calendar(self):
        self.assertEqual(previous(dt.date(2025, 1, 1)), "2024-12")
        self.assertEqual(
            (boundaries(self.month)[1] - boundaries(self.month)[0]).days, 29
        )
        for month in (3, 11):
            local = dt.datetime(2024, month, 10, 9, tzinfo=ZoneInfo("America/New_York"))
            self.assertEqual(
                previous(local.astimezone(dt.timezone.utc).date()),
                f"2024-{month - 1:02}",
            )

    def test_coverage_mirrors_and_unknowns(self):
        r = self.download(
            [
                self.row("2024-02-01", 7),
                {**self.row("2024-02-01", 25), "category": "with_mirrors"},
            ]
        )
        d = self.measured([r])
        p = d["packages"][0]
        self.assertEqual(
            (p["observed_downloads"], p["reported_days"], p["coverage"]),
            (7, 1, "partial"),
        )
        self.assertIsNone(p.get("change"))
        self.assertIsNone(d["projects"]["python"]["distinct_people"])
        self.assertIsNone(
            self.measured([self.download([])])["packages"][0]["observed_downloads"]
        )
        self.assertIsNone(
            self.measured()["projects"]["java"]["imported_package_events"]
        )

    def test_failed_refresh_preserves_evidence(self):
        r = self.download([self.row("2024-02-01", 4)])
        save(self.root / "cache" / digest(r["url"].encode()), r)
        failed = {k: v for k, v in r.items() if k != "sha256"}
        failed["status"] = "rate_limited"
        p = self.measured([failed])["packages"][0]
        self.assertEqual((p["observed_downloads"], p["coverage"]), (4, "stale"))

    def test_complete_comparisons_and_corrections(self):
        full = [
            self.row(f"2024-{m:02}-{day:02}", 1)
            for m, last in [(1, 31), (2, 29)]
            for day in range(1, last + 1)
        ]
        r = self.download(full)
        m = manifest(self.root, [r])
        d = report(self.root, m, self.month)
        self.assertEqual(d["packages"][0]["change"], -2)
        dest = write_report(self.root, d, m)
        self.assertEqual(write_report(self.root, d, m), dest)
        full[-1]["downloads"] = 5
        revised = manifest(self.root, [self.download(full)])
        self.assertNotEqual(
            write_report(self.root, report(self.root, revised, self.month), revised),
            dest,
        )
        self.assertEqual(
            json.loads((dest / "metrics.json").read_bytes()),
            report(self.root, m, self.month),
        )

    def test_identity_and_deduplication(self):
        ev = dict(
            id="example-1",
            time="2024-02-01T01:00:00Z",
            type="binary-download",
            package="com.salesforce.multicloudj:blob-client",
            origin_domain="salesforce.com",
            origin_company="Salesforce",
        )
        self.insert("scarf-events", [ev, ev])
        self.insert("scarf-events", [ev])
        d = self.measured()
        self.assertEqual(len(d["scarf_events"]), 1)
        self.assertEqual(d["scarf_events"][0]["review"], "internal")
        self.assertIsNone(d["projects"]["python"]["imported_success_events"])
        locked = normalize(
            "scarf-events",
            {
                **ev,
                "mtc_quota_exceeded": "true",
                "referer": "https://example.test/?token=SECRET",
            },
        )
        self.assertEqual(locked["domain"], "")
        self.assertNotIn("SECRET", str(locked))
        self.assertIn(
            "shared",
            normalize(
                "scarf-events",
                {
                    **ev,
                    "origin_domain": "example.org",
                    "origin_connection_type": "hosting",
                },
            )["review"],
        )
        with self.assertRaises(ValueError):
            normalize(
                "scarf-events", {**ev, "package": "com.salesforce.multicloudjx:bad"}
            )
        with self.assertRaises(ValueError):
            normalize("scarf-events", {**ev, "mock": True})

    def test_aliases_and_project_identity(self):
        self.assertEqual(normalized("MULTICLOUD_py.Common"), self.pkg)
        self.assertNotEqual(
            normalized("multicloud-py-blob-ali"),
            normalized("multicloud-py-blob-alibaba"),
        )
        info = dict(
            name=self.pkg,
            project_urls={"Repository": "https://github.com/salesforce/multicloud-py"},
        )
        self.assertTrue(associated(info, self.pkg))
        self.assertFalse(
            associated(
                {
                    **info,
                    "project_urls": {
                        "Home": "https://github.com.example.org/salesforce/multicloud-py"
                    },
                },
                self.pkg,
            )
        )

    def test_review_and_consent(self):
        review = dict(
            project="python",
            repository="example/repo",
            decision="accepted",
            relationship="independent",
        )
        for basis in ["fork", "demo", "index", "unrelated", "discussion"]:
            with self.assertRaises(ValueError):
                normalize("reviews", {**review, "basis": basis})
        with self.assertRaises(ValueError):
            normalize("confirmations", dict(project="java", confidential_use="no"))

    def test_rollups_stay_out_of_month(self):
        r = dict(
            company_name="Example",
            company_domain="example.org",
            last_seen="2024-02-01",
            funnel_stage="Investigation",
        )
        self.insert("scarf-companies", [r])
        self.insert("scarf-companies", [{**r, "ignored": "new export"}])
        d = self.measured()
        self.assertEqual(len(d["workspace_rollups"]), 1)
        self.assertIsNone(d["projects"]["java"]["observed_attributed_domains"])

    def test_tampered_archive_fails_verification(self):
        key = blob(self.root, b"abc")
        (self.root / "raw" / key).write_bytes(b"xyz")
        with self.assertRaises(ValueError):
            contents(self.root, key)


if __name__ == "__main__":
    unittest.main()

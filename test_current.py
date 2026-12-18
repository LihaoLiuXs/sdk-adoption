import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archive import UTC, read, save
from current import github_search, release_candidates
from current_report import command, organizations


class CurrentEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.start = dt.date(2026, 9, 20)
        self.end = dt.date(2026, 12, 18)
        self.names = ["multicloud-py-blob-aws"]
        self.row = dict(
            organization="Example",
            domain="example.org",
            relationship="external",
            package=self.names[0],
            kind="manifest",
            activity_date=str(self.start),
            observed_date=str(self.end),
            claim="Declared a runtime requirement",
            evidence_url="https://example.org/source",
            ownership_url="https://example.org/",
            reviewer="test",
        )

    def test_organizations_and_window(self):
        statement = {
            **self.row,
            "kind": "workload_statement",
            "evidence_url": "https://example.org/use",
        }
        expired = {**self.row, "domain": "older.org", "activity_date": "2026-09-19"}
        found = organizations(
            [self.row, self.row, statement, expired], self.names, self.start, self.end
        )
        self.assertEqual(
            [(r["domain"], r["label"], len(r["evidence"])) for r in found],
            [("example.org", "Confirmed use", 2)],
        )
        with self.assertRaises(ValueError):
            organizations(
                [self.row, {**self.row, "relationship": "internal"}],
                self.names,
                self.start,
                self.end,
            )

    def test_current_partial_month_and_errors(self):
        def fake_get(url, kind, subject):
            return None if subject == "2026-11-01" else {"data": []}

        checked = dt.datetime(2026, 12, 18, 3, 25, tzinfo=UTC)
        rows = release_candidates(fake_get, self.names, self.start, checked)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["start"], str(self.start))
        self.assertEqual(rows[-1]["until"], checked.isoformat())
        self.assertEqual(rows[2]["status"], "unavailable")
        with patch("current.subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(github_search("code", "x")["status"], "unavailable")

    def test_offline_output_and_links(self):
        data = dict(
            method="current-public-evidence-v1",
            window_start=str(self.start),
            started="2026-12-18T03:25:00+00:00",
            checked="2026-12-18T03:25:00+00:00",
            names=self.names,
            receipts=[],
            sources=[
                dict(
                    source="github_code",
                    status="partial",
                    query="x",
                    items=[
                        dict(repository="demo/a", url="https://example.org/x", path="x")
                    ],
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "input.json"
            save(snapshot, data)
            save(root / "current/ledger.json", {"evidence": [self.row]})
            report = command(root, snapshot)
            self.assertEqual(report, command(root, snapshot))
            data = read(report / "report.json")
            self.assertTrue(data["incomplete"])
            self.assertEqual(data["organizations"][0]["label"], "Integrated")
            self.assertTrue(
                (report / "../../../snapshots" / (data["snapshot"] + ".json")).exists()
            )
            self.assertIn("https://example.org/x", (report / "index.html").read_text())

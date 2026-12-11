"""Regression coverage for the evidence boundaries introduced in method v2."""

from datetime import date, timedelta
import unittest

from public_sources import calendar_days, click_rows, graph_counts, qualify_period


class PublicEvidence(unittest.TestCase):
    def test_registry_presence_and_package_status_both_required(self):
        start, end = date(2024, 2, 1), date(2024, 3, 1)
        stamp = "2024-03-10T09:00:00+00:00"
        rows = [
            {
                "date": (start + timedelta(days=i)).isoformat(),
                "category": "without_mirrors",
                "downloads": 100,
            }
            for i in range(29)
        ]

        def check(rows, **changes):
            pkg = dict(
                published="2023-01-01",
                coverage="unknown",
                expected_days=29,
                observed_downloads=None,
                reported_days=0,
                fetched=stamp,
            )
            pkg.update(changes)
            calendar = calendar_days(
                dict(type="overall_downloads", package="__all__", data=rows)
            )
            qualify_period(pkg, (stamp, calendar), start, end)
            return pkg

        self.assertEqual(check(rows)["observed_downloads"], 0)
        self.assertEqual(
            check(rows, observed_downloads=5, reported_days=2)["reported_days"], 2
        )
        self.assertEqual(check(rows, observed_downloads=5)["coverage"], "complete")
        for pkg in [
            check(rows[:-1]),
            check(rows, fetched=None),
            check(rows, published="2024-02-10"),
            check(rows, coverage="stale"),
            check(rows, fetched="2024-03-09T01:00:00Z"),
        ]:
            self.assertIsNone(pkg["observed_downloads"])
            self.assertNotEqual(pkg["coverage"], "complete")

    def test_incomplete_query_is_never_a_negative_finding(self):
        with self.assertRaises(ValueError):
            click_rows(
                "clickpy_declarations",
                dict(rows=0, data=[], exception="read limit"),
                set(),
                "2026-11",
            )
        data = dict(
            rows=2,
            data=[
                dict(
                    period="2026-10-01", name="example", version="1", dependency="sdk"
                ),
                dict(
                    period="2026-11-01", name="example", version="2", dependency="sdk"
                ),
            ],
        )
        self.assertEqual(
            click_rows("clickpy_declarations", data, {"sdk"}, "2026-11"),
            [dict(name="example", version="2", dependency="sdk")],
        )

    def test_version_totals_reconcile_with_installer_counts(self):
        row = dict(
            project="sdk",
            version="1",
            active_days=2,
            downloads="5",
            by_installer={"pip": "2", "": "3"},
        )
        data = dict(rows=1, data=[row])
        got = click_rows("clickpy_versions", data, {"sdk"}, "2026-11")
        self.assertEqual(got[0]["by_installer"], {"pip": 2, "": 3})
        row["downloads"] = "6"
        with self.assertRaises(ValueError):
            click_rows("clickpy_versions", data, {"sdk"}, "2026-11")

    def test_missing_dependent_count_is_unknown(self):
        with self.assertRaises(ValueError):
            graph_counts({})
        counts = dict(
            dependentCount=3, directDependentCount=2, indirectDependentCount=2
        )
        self.assertEqual(graph_counts(counts)["dependentCount"], 3)

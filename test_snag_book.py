"""Tests for snag_book. Run: python -m unittest -v

Every date is explicit; nothing here reads the local clock or timezone.
"""

import argparse
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import snag_book as sb

HERE = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(HERE, "snag_book.py")


def slurp(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="snag-book-test-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.store = os.path.join(self.dir, "book.json")

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, CLI, "--store", self.store] + list(argv),
            capture_output=True, text=True)

    def ok(self, *argv):
        r = self.run_cli(*argv)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def fail(self, *argv):
        r = self.run_cli(*argv)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout, "")
        return r.stderr

    def job(self, total="45,000", holdback="10", items=3, on="2026-11-20"):
        self.ok("init")
        self.ok("job", "Wardrobe", "--site", "3BHK Powai", "--on", on,
                "--total", total, "--holdback", holdback)
        for k in range(items):
            self.ok("item", "1", "Item %d" % (k + 1))

    def status(self, as_of):
        return self.ok("status", "1", "--as-of", as_of)


class ParseTests(unittest.TestCase):
    def test_date(self):
        self.assertEqual(sb.parse_date("2026-12-09"), datetime.date(2026, 12, 9))
        for bad in ("09-12-2026", "2026-13-01", "", "2026-02-30"):
            with self.assertRaises(argparse.ArgumentTypeError):
                sb.parse_date(bad)

    def test_paise(self):
        self.assertEqual(sb.parse_paise("45,000"), 4500000)
        self.assertEqual(sb.parse_paise("0.5"), 50)
        for bad in ("-1", "1.234", "x", "", "1e3"):
            with self.assertRaises(argparse.ArgumentTypeError):
                sb.parse_paise(bad)

    def test_positive_paise(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            sb.parse_positive_paise("0")
        self.assertEqual(sb.parse_positive_paise("1"), 100)

    def test_percent(self):
        self.assertEqual(sb.parse_percent("0"), 0)
        self.assertEqual(sb.parse_percent("100"), 100)
        for bad in ("101", "-1", "10.5", "ten", ""):
            with self.assertRaises(argparse.ArgumentTypeError):
                sb.parse_percent(bad)

    def test_nonblank(self):
        self.assertEqual(sb.parse_nonblank("  a   b "), "a b")
        with self.assertRaises(argparse.ArgumentTypeError):
            sb.parse_nonblank("  ")

    def test_fmt_and_holdback_rounding(self):
        self.assertEqual(sb.fmt(5), "Rs 0.05")
        self.assertEqual(sb.holdback_amount({"total": 4500000, "holdback_pct": 10}), 450000)
        # 33.33 x 15% = 4.9995 -> half up to 5.00 (500 paise)
        self.assertEqual(sb.holdback_amount({"total": 3333, "holdback_pct": 15}), 500)
        # 0.05 x 50% = 2.5 paise -> 3
        self.assertEqual(sb.holdback_amount({"total": 5, "holdback_pct": 50}), 3)
        self.assertEqual(sb.holdback_amount({"total": 5, "holdback_pct": 0}), 0)


class StoreTests(Base):
    def test_init_twice(self):
        self.assertIn("created snag-book store", self.ok("init"))
        self.assertIn("already exists", self.fail("init"))

    def test_missing_store(self):
        self.assertIn("run init first", self.fail("list"))

    def test_corrupt_store(self):
        with open(self.store, "w") as f:
            f.write("{nope")
        self.assertIn("cannot read store", self.fail("list"))

    def test_wrong_kind_of_store(self):
        with open(self.store, "w") as f:
            json.dump({"version": 1, "treatments": []}, f)
        self.assertIn("not a snag-book store", self.fail("list"))

    def test_atomic_replace_keeps_old_store(self):
        self.ok("init")
        before = slurp(self.store)
        data = sb.load(self.store)
        data["jobs"].append({"id": 99})
        with mock.patch("snag_book.os.replace", side_effect=OSError("disk gone")):
            with self.assertRaises(OSError):
                sb.save(self.store, data)
        self.assertEqual(slurp(self.store), before)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])

    def test_no_temp_file_left(self):
        self.job()
        self.assertEqual(os.listdir(self.dir), ["book.json"])


class JobTests(Base):
    def test_job_output(self):
        self.ok("init")
        out = self.ok("job", "Wardrobe", "--site", "Flat", "--on", "2026-11-20",
                      "--total", "45,000", "--holdback", "10")
        self.assertIn("job #1: Wardrobe (Flat), agreed Rs 45000.00, holdback 10% = Rs 4500.00", out)

    def test_default_holdback_zero(self):
        self.ok("init")
        out = self.ok("job", "X", "--site", "S", "--on", "2026-11-20", "--total", "100")
        self.assertIn("holdback 0% = Rs 0.00", out)

    def test_bad_inputs_change_nothing(self):
        self.ok("init")
        before = slurp(self.store)
        for argv in (
            ["job", "X", "--site", "S", "--on", "2026-13-01", "--total", "100"],
            ["job", "X", "--site", "S", "--on", "2026-11-20", "--total", "0"],
            ["job", "X", "--site", "S", "--on", "2026-11-20", "--total", "100", "--holdback", "101"],
            ["job", " ", "--site", "S", "--on", "2026-11-20", "--total", "100"],
        ):
            self.assertEqual(self.run_cli(*argv).returncode, 2, argv)
        self.assertEqual(slurp(self.store), before)

    def test_item_unknown_job(self):
        self.ok("init")
        self.assertIn("no job #3", self.fail("item", "3", "x"))

    def test_ids_increase(self):
        self.job()
        out = self.ok("job", "Second", "--site", "S", "--on", "2026-12-01", "--total", "10")
        self.assertIn("job #2", out)


class StateTests(Base):
    def setUp(self):
        super().setUp()
        self.job()

    def test_all_unchecked_to_start(self):
        out = self.status("2026-11-21")
        self.assertIn("3 item(s): 0 ok, 0 defect, 0 fixed but not rechecked, 3 not checked", out)

    def test_ok_defect_fixed_ok_path(self):
        self.ok("defect", "1", "1", "--on", "2026-11-25", "--note", "gap")
        self.assertIn("[defect]", self.status("2026-11-26"))
        self.ok("fixed", "1", "1", "--on", "2026-11-27")
        self.assertIn("[fixed]", self.status("2026-11-28"))
        self.ok("ok", "1", "1", "--on", "2026-11-29")
        self.assertIn("1 ok", self.status("2026-11-30"))

    def test_fixed_still_open(self):
        for n in "123":
            self.ok("ok", "1", n, "--on", "2026-11-25")
        self.ok("defect", "1", "2", "--on", "2026-11-26")
        self.ok("fixed", "1", "2", "--on", "2026-11-27")
        out = self.status("2026-11-28")
        self.assertIn("open: item 2 Item 2 [fixed]", out)
        self.assertIn("most you can have paid under your rule now: Rs 40500.00", out)

    def test_fixed_needs_a_defect(self):
        self.assertIn("only a defect can be marked fixed", self.fail("fixed", "1", "1", "--on", "2026-11-25"))
        self.ok("ok", "1", "1", "--on", "2026-11-25")
        self.assertIn("only a defect can be marked fixed", self.fail("fixed", "1", "1", "--on", "2026-11-26"))

    def test_defect_must_be_fixed_before_recheck(self):
        self.ok("defect", "1", "1", "--on", "2026-11-25")
        self.assertIn("mark it fixed first", self.fail("ok", "1", "1", "--on", "2026-11-26"))
        self.assertIn("mark it fixed first", self.fail("defect", "1", "1", "--on", "2026-11-26"))

    def test_fixed_item_can_fail_recheck(self):
        self.ok("defect", "1", "1", "--on", "2026-11-25")
        self.ok("fixed", "1", "1", "--on", "2026-11-26")
        self.ok("defect", "1", "1", "--on", "2026-11-27")
        self.assertIn("1 defect", self.status("2026-11-28"))

    def test_ok_item_can_become_defect_later(self):
        self.ok("ok", "1", "1", "--on", "2026-11-25")
        self.ok("defect", "1", "1", "--on", "2026-12-20", "--note", "warped")
        self.assertIn("1 ok", self.status("2026-12-01"))
        self.assertIn("1 defect", self.status("2026-12-21"))

    def test_dates_cannot_go_back(self):
        self.ok("ok", "1", "1", "--on", "2026-11-25")
        self.assertIn("dates cannot go back", self.fail("defect", "1", "1", "--on", "2026-11-24"))

    def test_same_day_events_allowed(self):
        self.ok("defect", "1", "1", "--on", "2026-11-25")
        self.ok("fixed", "1", "1", "--on", "2026-11-25")

    def test_date_before_job_rejected(self):
        self.assertIn("before the job date", self.fail("ok", "1", "1", "--on", "2026-11-19"))

    def test_unknown_item(self):
        self.assertIn("has no item 9", self.fail("ok", "1", "9", "--on", "2026-11-25"))

    def test_status_as_of_hides_later_events(self):
        self.ok("ok", "1", "1", "--on", "2026-12-10")
        self.assertIn("0 ok", self.status("2026-12-09"))
        self.assertIn("1 ok", self.status("2026-12-10"))


class HoldbackTests(Base):
    def test_cap_while_open(self):
        self.job()
        out = self.status("2026-11-21")
        self.assertIn("your holdback rule: 10% = Rs 4500.00", out)
        self.assertIn("most you can have paid under your rule now: Rs 40500.00", out)
        self.assertIn("you can still pay under your rule: Rs 40500.00", out)

    def test_cap_released_when_all_ok(self):
        self.job()
        for n in "123":
            self.ok("ok", "1", n, "--on", "2026-11-25")
        out = self.status("2026-11-26")
        self.assertIn("most you can have paid under your rule now: Rs 45000.00", out)

    def test_cap_closes_again_on_new_defect(self):
        self.job()
        for n in "123":
            self.ok("ok", "1", n, "--on", "2026-11-25")
        self.ok("defect", "1", "3", "--on", "2026-12-02")
        self.assertIn("Rs 40500.00", self.status("2026-12-03"))
        self.assertIn("Rs 45000.00", self.status("2026-12-01"))

    def test_overpaid_while_open(self):
        self.job()
        self.ok("pay", "1", "42,000", "--on", "2026-11-22")
        out = self.status("2026-11-23")
        self.assertIn("paid Rs 1500.00 MORE than your rule allows while items are open", out)

    def test_paid_exactly_at_cap(self):
        self.job()
        self.ok("pay", "1", "40,500", "--on", "2026-11-22")
        out = self.status("2026-11-23")
        self.assertIn("you can still pay under your rule: Rs 0.00", out)
        self.assertNotIn("MORE", out)

    def test_no_items_keeps_holdback(self):
        self.job(items=0)
        out = self.status("2026-11-21")
        self.assertIn("no items recorded, so the holdback stays unpaid", out)
        self.assertIn("most you can have paid under your rule now: Rs 40500.00", out)

    def test_zero_holdback(self):
        self.job(holdback="0")
        out = self.status("2026-11-21")
        self.assertIn("most you can have paid under your rule now: Rs 45000.00", out)

    def test_full_holdback(self):
        self.job(holdback="100")
        out = self.status("2026-11-21")
        self.assertIn("most you can have paid under your rule now: Rs 0.00", out)

    def test_payments_after_as_of_not_counted(self):
        self.job()
        self.ok("pay", "1", "10,000", "--on", "2026-12-01")
        out = self.status("2026-11-25")
        self.assertIn("paid: Rs 0.00", out)
        self.assertIn("1 payment(s) dated after the as-of date are not counted", out)

    def test_payment_before_job_rejected(self):
        self.job()
        self.assertIn("before the job date", self.fail("pay", "1", "10", "--on", "2026-11-19"))

    def test_payment_must_be_positive(self):
        self.job()
        self.assertEqual(self.run_cli("pay", "1", "0", "--on", "2026-11-21").returncode, 2)

    def test_status_before_job_rejected(self):
        self.job()
        self.assertIn("before the job date", self.fail("status", "1", "--as-of", "2026-11-19"))

    def test_status_requires_as_of(self):
        self.job()
        self.assertEqual(self.run_cli("status", "1").returncode, 2)


class SheetTests(Base):
    def setUp(self):
        super().setUp()
        self.job()
        self.ok("ok", "1", "1", "--on", "2026-11-25")
        self.ok("defect", "1", "2", "--on", "2026-11-26", "--note", "sticks")

    def test_sheet_lines(self):
        out = self.ok("sheet", "1", "--as-of", "2026-11-30")
        self.assertIn("1. Item 1: ok on 2026-11-25", out)
        self.assertIn("2. Item 2: defect on 2026-11-26 - sticks", out)
        self.assertIn("3. Item 3: not checked", out)
        self.assertIn("These are my own dated notes.", out)

    def test_sheet_as_of_earlier(self):
        out = self.ok("sheet", "1", "--as-of", "2026-11-25")
        self.assertIn("2. Item 2: not checked", out)

    def test_sheet_area(self):
        self.ok("item", "1", "Hinges", "--area", "kitchen")
        out = self.ok("sheet", "1", "--as-of", "2026-11-30")
        self.assertIn("4. Hinges (kitchen): not checked", out)

    def test_sheet_no_items(self):
        os.remove(self.store)
        self.job(items=0)
        self.assertIn("(no items)", self.ok("sheet", "1", "--as-of", "2026-11-21"))

    def test_list(self):
        self.assertIn("#1 2026-11-20 | Wardrobe | 3BHK Powai | Rs 45000.00 | 3 item(s)", self.ok("list"))

    def test_list_empty(self):
        os.remove(self.store)
        self.ok("init")
        self.assertEqual(self.ok("list"), "no jobs\n")


class MainTests(unittest.TestCase):
    def test_main_returns_zero(self):
        d = tempfile.mkdtemp(prefix="snag-book-main-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        buf = io.StringIO()
        self.assertEqual(sb.main(["--store", os.path.join(d, "s.json"), "init"], out=buf), 0)
        self.assertIn("created snag-book store", buf.getvalue())


if __name__ == "__main__":
    unittest.main()

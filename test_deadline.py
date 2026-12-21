"""Edge-case suite. Run: python3 -m unittest -v"""
import unittest
from datetime import timezone

from deadline import DeadlineError, convert, main, parse


class Normal(unittest.TestCase):
    def test_utc_to_tokyo(self):
        r = convert("2026-12-21 18:00", "UTC", ["Asia/Tokyo"])
        self.assertEqual(r["conversions"]["Asia/Tokyo"]["local"],
                         "2026-12-22 03:00:00")

    def test_offset_input(self):
        dt = parse("2026-12-21T18:00:00Z", None)
        self.assertEqual(dt.utcoffset().total_seconds(), 0)

    def test_offset_without_colon(self):
        dt = parse("2026-01-01 09:00+0900", None)
        self.assertEqual(dt.astimezone(timezone.utc).hour, 0)

    def test_fractional_seconds(self):
        dt = parse("2026-01-01 00:00:00.5Z", None)
        self.assertEqual(dt.microsecond, 500000)

    def test_multiple_targets(self):
        r = convert("2026-06-01 12:00", "UTC",
                    ["Asia/Tokyo", "Europe/London", "America/New_York"])
        self.assertEqual(len(r["conversions"]), 3)


class DstGap(unittest.TestCase):
    # 2026-03-08 02:30 never happens in New York (clocks jump 02:00->03:00).
    def test_gap_rejected_by_default(self):
        with self.assertRaises(DeadlineError):
            parse("2026-03-08 02:30", "America/New_York")

    def test_gap_shift_forward(self):
        dt = parse("2026-03-08 02:30", "America/New_York",
                   on_gap="shift-forward")
        self.assertEqual(dt.strftime("%H:%M"), "03:00")
        self.assertEqual(dt.tzname(), "EDT")

    def test_london_gap(self):
        with self.assertRaises(DeadlineError):
            parse("2026-03-29 01:30", "Europe/London")

    def test_apia_skipped_day(self):
        # Samoa skipped 2011-12-30 entirely.
        with self.assertRaises(DeadlineError):
            parse("2011-12-30 12:00", "Pacific/Apia")
        dt = parse("2011-12-30 12:00", "Pacific/Apia",
                   on_gap="shift-forward")
        self.assertEqual(dt.strftime("%Y-%m-%d"), "2011-12-31")


class DstFold(unittest.TestCase):
    # 2026-11-01 01:30 happens twice in New York (EDT then EST).
    def test_fold_rejected_by_default(self):
        with self.assertRaises(DeadlineError):
            parse("2026-11-01 01:30", "America/New_York")

    def test_fold_earlier_is_edt(self):
        dt = parse("2026-11-01 01:30", "America/New_York", on_fold="earlier")
        self.assertEqual(dt.tzname(), "EDT")

    def test_fold_later_is_est_one_hour_after(self):
        early = parse("2026-11-01 01:30", "America/New_York", on_fold="earlier")
        late = parse("2026-11-01 01:30", "America/New_York", on_fold="later")
        self.assertEqual(late.tzname(), "EST")
        gap = late.astimezone(timezone.utc) - early.astimezone(timezone.utc)
        self.assertEqual(gap.total_seconds(), 3600)

    def test_southern_hemisphere_fold(self):
        # Sydney falls back 2026-04-05 03:00 -> 02:00.
        with self.assertRaises(DeadlineError):
            parse("2026-04-05 02:30", "Australia/Sydney")


class Hostile(unittest.TestCase):
    def bad(self, text, zone="UTC"):
        with self.assertRaises(DeadlineError):
            parse(text, zone)

    def test_empty_and_blank(self):
        self.bad(""); self.bad("   "); self.bad("\n\t")

    def test_huge_input(self):
        self.bad("2026-01-01 00:00" + "9" * 100000)

    def test_garbage(self):
        for s in ["tomorrow", "2026/01/01 00:00", "01-01-2026 00:00",
                  "2026-01-01", "2026-01-01 00:00 UTC", "'; DROP TABLE--",
                  "2026-01-01T00:00:00+09:00:00", "2026-1-1 0:0"]:
            self.bad(s)

    def test_impossible_dates(self):
        for s in ["2026-02-30 00:00", "2026-13-01 00:00", "2026-01-32 00:00",
                  "2026-01-01 24:00", "2026-01-01 00:60", "2025-02-29 00:00"]:
            self.bad(s)

    def test_leap_second_rejected(self):
        self.bad("2016-12-31 23:59:60", None)

    def test_leap_day_ok(self):
        self.assertEqual(parse("2024-02-29 12:00", "UTC").day, 29)

    def test_year_bounds(self):
        self.bad("1969-12-31 23:59"); self.bad("2101-01-01 00:00")

    def test_offset_out_of_range(self):
        self.bad("2026-01-01 00:00+15:00", None)
        self.bad("2026-01-01 00:00+09:60", None)
        self.bad("2026-01-01 00:00+14:01", None)

    def test_naive_without_zone_refused(self):
        self.bad("2026-01-01 00:00", None)

    def test_offset_plus_from_zone_is_ambiguous(self):
        self.bad("2026-01-01 00:00+09:00", "Asia/Tokyo")

    def test_unknown_and_pathological_zones(self):
        for z in ["Mars/Olympus", "../etc/passwd", "/etc/passwd", "", "A" * 100]:
            with self.assertRaises(DeadlineError):
                parse("2026-01-01 00:00", z)

    def test_no_targets_and_too_many(self):
        with self.assertRaises(DeadlineError):
            convert("2026-01-01 00:00", "UTC", [])
        with self.assertRaises(DeadlineError):
            convert("2026-01-01 00:00", "UTC", ["UTC"] * 51)


class Cli(unittest.TestCase):
    def test_cli_ok(self):
        self.assertEqual(
            main(["2026-12-21 18:00", "--from", "UTC", "--to", "Asia/Tokyo"]), 0)

    def test_cli_bad_input_exit_1_not_crash(self):
        self.assertEqual(
            main(["nonsense", "--from", "UTC", "--to", "Asia/Tokyo"]), 1)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Deadline converter that refuses to guess at DST gaps and folds.

A wall-clock time like "2026-03-08 02:30" in America/New_York never
happens (spring-forward gap), and "2026-11-01 01:30" happens twice
(fall-back fold). Most converters silently pick one. This one detects
both by round-tripping through UTC and makes the caller choose a policy.

Usage:
    python3 deadline.py "2026-12-21 18:00" --from UTC --to Asia/Tokyo
    python3 deadline.py "2026-11-01 01:30" --from America/New_York \
        --to UTC --on-fold earlier
    echo "2026-12-21T18:00:00Z" | python3 deadline.py --batch --to Asia/Tokyo
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_INPUT = 200          # hostile-input guard: no real timestamp is longer
MAX_ZONES = 50
MIN_YEAR, MAX_YEAR = 1970, 2100

# Strict shape first, so datetime never sees creative garbage.
ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})"
    r"(?::(\d{2})(?:\.(\d{1,6}))?)?"
    r"(Z|[+-]\d{2}:?\d{2})?$"
)


class DeadlineError(ValueError):
    """Input we reject with a reason instead of guessing."""


def _zone(name: str) -> ZoneInfo:
    if not name or len(name) > 64 or ".." in name or name.startswith("/"):
        raise DeadlineError(f"invalid time zone name: {name!r}")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise DeadlineError(f"unknown time zone: {name!r}") from None


def _parse_offset(text: str) -> timezone:
    if text == "Z":
        return timezone.utc
    sign = 1 if text[0] == "+" else -1
    digits = text[1:].replace(":", "")
    hours, minutes = int(digits[:2]), int(digits[2:])
    if minutes > 59 or hours > 14 or (hours == 14 and minutes):
        raise DeadlineError(f"UTC offset out of range: {text}")
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _classify(naive: datetime, zone: ZoneInfo) -> str:
    """Return 'normal', 'gap' (never occurs) or 'fold' (occurs twice).

    Round-trip both fold interpretations through UTC: a wall time is
    real only if converting back reproduces it exactly.
    """
    real = []
    for fold in (0, 1):
        aware = naive.replace(tzinfo=zone, fold=fold)
        back = aware.astimezone(timezone.utc).astimezone(zone)
        if back.replace(tzinfo=None) == naive and back.utcoffset() == aware.utcoffset():
            real.append(aware.utcoffset())
    if not real:
        return "gap"
    if len(set(real)) > 1:
        return "fold"
    return "normal"


def _resolve_gap(naive: datetime, zone: ZoneInfo, policy: str) -> datetime:
    if policy == "reject":
        raise DeadlineError(
            f"{naive:%Y-%m-%d %H:%M} does not exist in {zone} "
            "(DST spring-forward gap); use --on-gap shift-forward to move "
            "to the first valid instant"
        )
    # shift-forward: binary-search the transition instant. The first
    # valid wall time is where the offset changes; probe minute steps
    # up to 48h (some zones have skipped a whole day, e.g. Pacific/Apia).
    probe = naive
    for _ in range(48 * 60):
        probe += timedelta(minutes=1)
        if _classify(probe, zone) != "gap":
            return probe.replace(tzinfo=zone)
    raise DeadlineError(f"no valid time within 48h after {naive} in {zone}")


def parse(text: str, from_zone: str | None,
          on_gap: str = "reject", on_fold: str = "reject") -> datetime:
    """Parse one timestamp into an aware datetime, or raise DeadlineError."""
    if not isinstance(text, str):
        raise DeadlineError("input must be text")
    text = text.strip()
    if not text:
        raise DeadlineError("empty input")
    if len(text) > MAX_INPUT:
        raise DeadlineError(f"input too long ({len(text)} > {MAX_INPUT} chars)")
    m = ISO_RE.match(text)
    if not m:
        raise DeadlineError(
            "expected 'YYYY-MM-DD HH:MM[:SS][Z|+HH:MM]', got: " + text[:60])
    year, mon, day, hh, mm, ss, frac, offset = m.groups()
    if ss == "60":
        raise DeadlineError("leap seconds are not supported (23:59:60)")
    micro = int((frac or "0").ljust(6, "0"))
    try:
        naive = datetime(int(year), int(mon), int(day), int(hh), int(mm),
                         int(ss or 0), micro)
    except ValueError as exc:  # Feb 30, month 13, hour 24, ...
        raise DeadlineError(f"invalid date/time: {exc}") from None
    if not MIN_YEAR <= naive.year <= MAX_YEAR:
        raise DeadlineError(f"year must be {MIN_YEAR}-{MAX_YEAR}")

    if offset:
        if from_zone:
            raise DeadlineError(
                "input already carries a UTC offset; --from would be ambiguous")
        return naive.replace(tzinfo=_parse_offset(offset))

    if not from_zone:
        raise DeadlineError(
            "naive time with no offset: pass --from ZONE so we do not guess")
    zone = _zone(from_zone)
    kind = _classify(naive, zone)
    if kind == "gap":
        return _resolve_gap(naive, zone, on_gap)
    if kind == "fold":
        if on_fold == "reject":
            raise DeadlineError(
                f"{naive:%Y-%m-%d %H:%M} occurs twice in {zone} "
                "(DST fall-back fold); use --on-fold earlier|later")
        return naive.replace(tzinfo=zone, fold=0 if on_fold == "earlier" else 1)
    return naive.replace(tzinfo=zone)


def convert(text: str, from_zone: str | None, to_zones: list[str],
            on_gap: str = "reject", on_fold: str = "reject") -> dict:
    if not to_zones:
        raise DeadlineError("pass at least one --to ZONE")
    if len(to_zones) > MAX_ZONES:
        raise DeadlineError(f"too many target zones (max {MAX_ZONES})")
    instant = parse(text, from_zone, on_gap, on_fold)
    out = {"input": text.strip(), "utc": instant.astimezone(timezone.utc).isoformat(),
           "conversions": {}}
    for name in to_zones:
        local = instant.astimezone(_zone(name))
        out["conversions"][name] = {
            "local": local.strftime("%Y-%m-%d %H:%M:%S"),
            "offset": local.strftime("%z"),
            "abbrev": local.tzname(),
            "iso": local.isoformat(),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("time", nargs="?", help="'YYYY-MM-DD HH:MM[:SS][offset]'")
    p.add_argument("--from", dest="from_zone", help="zone of a naive input time")
    p.add_argument("--to", action="append", required=True, help="target zone (repeatable)")
    p.add_argument("--on-gap", choices=("reject", "shift-forward"), default="reject")
    p.add_argument("--on-fold", choices=("reject", "earlier", "later"), default="reject")
    p.add_argument("--batch", action="store_true",
                   help="read one timestamp per line from stdin; "
                        "bad lines report an error and processing continues")
    p.add_argument("--json", action="store_true", help="emit JSON")
    args = p.parse_args(argv)

    lines = [ln for ln in sys.stdin.read().splitlines() if ln.strip()] \
        if args.batch else [args.time]
    if not args.batch and not args.time:
        p.error("give a time argument or --batch")
    if args.batch and len(lines) > 10000:
        print("error: batch too large (max 10000 lines)", file=sys.stderr)
        return 2

    status = 0
    for line in lines:
        try:
            result = convert(line, args.from_zone, args.to,
                             args.on_gap, args.on_fold)
        except DeadlineError as exc:
            status = 1
            if args.json:
                print(json.dumps({"input": line, "error": str(exc)}))
            else:
                print(f"error: {exc}", file=sys.stderr)
            continue
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            for zone, c in result["conversions"].items():
                print(f"{c['local']} {c['abbrev']} (UTC{c['offset'][:3]}:"
                      f"{c['offset'][3:]})  {zone}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())

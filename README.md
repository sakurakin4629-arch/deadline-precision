# deadline — a converter that refuses to guess

**Discipline: Precision** (Code Olympics Winter Championship 2026)

Most timezone converters silently guess when a wall-clock time is
impossible or ambiguous. `2026-03-08 02:30` in New York never happens
(DST spring-forward gap); `2026-11-01 01:30` happens twice (fall-back
fold). For a submission deadline, a silent guess is a missed deadline.
This tool detects both by round-tripping through UTC and makes the
caller pick an explicit policy.

## Run

```sh
python3 deadline.py "2026-12-21 18:00" --from UTC --to Asia/Tokyo
# 2026-12-22 03:00:00 JST (UTC+09:00)  Asia/Tokyo

python3 deadline.py "2026-11-01 01:30" --from America/New_York --to UTC
# error: ... occurs twice ... use --on-fold earlier|later   (exit 1)

python3 deadline.py "2026-03-08 02:30" --from America/New_York \
    --to UTC --on-gap shift-forward

printf '2026-12-21T18:00:00Z\nnonsense\n' | \
    python3 deadline.py --batch --to Asia/Tokyo --json
```

Python 3.9+, standard library only (`zoneinfo`).

## Test

```sh
python3 -m unittest -v
```

## Edge cases covered (each has a test)

- DST gap rejected by default; `--on-gap shift-forward` moves to the
  first valid instant — including Pacific/Apia, which skipped the
  whole of 2011-12-30.
- DST fold rejected by default; `--on-fold earlier|later` picks the
  first (EDT) or second (EST) occurrence, exactly one hour apart.
  Southern-hemisphere folds (Australia/Sydney) too.
- Naive input with no `--from` is refused rather than assumed local;
  input carrying an offset plus `--from` is refused as ambiguous.
- Hostile input: empty/blank, 100k-character input, garbage formats,
  Feb 30, month 13, hour 24, leap second `23:59:60`, years outside
  1970–2100, offsets beyond ±14:00, unknown/pathological zone names
  (`../etc/passwd`), zero or 51+ target zones.
- Batch mode: a bad line reports its error and processing continues;
  exit code is 1 if any line failed, 0 only if all succeeded.

## Not handled

- Leap seconds (rejected with a reason, not converted).
- Pre-1970 / post-2100 dates (rejected; tzdata before 1970 is
  unreliable enough that guessing would be worse).
- Free-text dates ("next Friday") — strict ISO shape only.

## AI tools

Built with an AI coding assistant (Muse) during the event window:
design, implementation, and tests were AI-written and then verified by
running the suite. The team member can explain every part: the core is
the round-trip classification in `_classify`.

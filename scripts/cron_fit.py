#!/usr/bin/env python3
"""
Fit a daily cron slot to GitHub's start delay.

GitHub starts a scheduled workflow hours after its cron slot, and the delay
drifts: a median of 5.2 hours in 2026-10 and 7.8 hours in late 2026-11. A
frequent cron does not get around it. An hourly one ran 7 times in 70 slots
(2026-11-28 to 12-01), the runs 5 to 15 hours apart. So each paper has one
daily slot, placed early enough that the delayed start lands in the window
that matters, and this script re-fits the slot from the run history.

  python3 scripts/cron_fit.py --since 2026-12-02 \\
      --source maxspevack/fishwrap:demo.yml:01:47 \\
      --source maxspevack/dailyclamour.com:refresh.yml:02:07

A source is repo:workflow:HH:MM, the UTC slot the workflow's cron had over the
period read. Leave out runs from before a slot change with --since; their
delays would be measured against the wrong slot.

The Clamour's repository was rebuilt on 2026-12-27. Its scheduled runs from
before that day are in maxspevack/dailyclamour.com-archive, which only its
owner can read; name it as one more source to count them.

It prints the delay quantiles and, for each candidate slot, the share of the
observed delays that would start the build inside the window (00:00 to 06:00
America/Los_Angeles unless told otherwise): as observed, and if every delay
grew by one or two hours. It assumes the delay does not depend on the hour of
the slot, which the history cannot show for slots it has never used.
"""
import argparse
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def delay_hours(created: datetime, slot: time) -> float:
    """Hours from the most recent `slot` (UTC) to `created`."""
    at = created.replace(hour=slot.hour, minute=slot.minute, second=0, microsecond=0)
    if at > created:
        at -= timedelta(days=1)
    return (created - at).total_seconds() / 3600


def shares(delays, slot: time, *, tz: str, window=(0, 6), drift=0.0, on: date) -> tuple[float, float, float]:
    """(inside, early, late): where slot + delay + drift lands against the first window after the slot."""
    zone = ZoneInfo(tz)
    fired = datetime.combine(on, slot, tzinfo=timezone.utc)
    local = fired.astimezone(zone)
    opens = local.replace(hour=window[0], minute=0, second=0, microsecond=0)
    if opens < local:
        opens += timedelta(days=1)
    closes = opens + timedelta(hours=window[1] - window[0])
    starts = [fired + timedelta(hours=d + drift) for d in delays]
    n = len(starts)
    return (sum(opens <= s < closes for s in starts) / n,
            sum(s < opens for s in starts) / n,
            sum(s >= closes for s in starts) / n)


def scheduled_starts(repo: str, workflow: str, since: str) -> list[datetime]:
    out = subprocess.run(
        ["gh", "api", "--paginate",
         f"repos/{repo}/actions/workflows/{workflow}/runs?event=schedule&per_page=100&created=>={since}",
         "--jq", ".workflow_runs[].created_at"],
        check=True, stdout=subprocess.PIPE, text=True,
    ).stdout
    return [datetime.fromisoformat(line.replace("Z", "+00:00")) for line in out.split()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", action="append", required=True, help="repo:workflow:HH:MM (the UTC slot in effect)")
    ap.add_argument("--since", required=True, help="YYYY-MM-DD; read scheduled runs created on or after it")
    ap.add_argument("--timezone", default="America/Los_Angeles")
    ap.add_argument("--window", default="0-6", help="local hours the start should land in, e.g. 0-6")
    a = ap.parse_args(argv)
    window = tuple(int(h) for h in a.window.split("-"))

    delays = []
    for src in a.source:
        repo, workflow, hh, mm = src.split(":")
        got = [delay_hours(c, time(int(hh), int(mm))) for c in scheduled_starts(repo, workflow, a.since)]
        print(f"{repo} {workflow}, slot {hh}:{mm} UTC: {len(got)} scheduled runs since {a.since}")
        delays += got
    if not delays:
        print("no scheduled runs to fit")
        return 1
    d = sorted(delays)
    q = lambda f: d[min(len(d) - 1, int(f * len(d)))]
    print(f"start delay, hours (n={len(d)}): min {d[0]:.1f}, p10 {q(.1):.1f}, median {q(.5):.1f}, p90 {q(.9):.1f}, max {d[-1]:.1f}")

    today = datetime.now(timezone.utc).date()
    print(f"\nslot (UTC)   start inside {window[0]:02d}:00-{window[1]:02d}:00 {a.timezone}: as observed / +1 h / +2 h   (early, late as observed)")
    best = None
    for minutes in range(0, 24 * 60, 20):
        slot = time(minutes // 60, minutes % 60)
        row = [shares(d, slot, tz=a.timezone, window=window, drift=x, on=today) for x in (0, 1, 2)]
        worst = min(r[0] for r in row)
        if best is None or worst > best[0]:
            best = (worst, slot)
        if row[0][0] >= 0.5:
            print(f"  {slot:%H:%M}        {row[0][0]:4.0%} / {row[1][0]:4.0%} / {row[2][0]:4.0%}   ({row[0][1]:.0%}, {row[0][2]:.0%})")
    print(f"\nbest worst case across the three: {best[1]:%H:%M} UTC, inside the window at least {best[0]:.0%} of the time")
    return 0


if __name__ == "__main__":
    sys.exit(main())

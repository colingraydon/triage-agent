"""Decides whether the daily run is due.

GitHub often starts scheduled workflows hours late, so one cron entry can't hit a
time of day. The workflow asks to be woken often instead, and the first wake-up
after noon New York time does the day's run. In practice wake-ups come 5 to 8
hours apart, so one that comes after 9am waits for noon. That gives a 9-hour
window to get the report out by 6pm. Uses only the standard library, so that the
check needs no install step.

    python3 -m triage.schedule data/last_run    waits if needed, then prints true or false
"""

import sys
import time as clock
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RUN_AT = time(12, 0, tzinfo=ZoneInfo("America/New_York"))
WINDOW = timedelta(hours=12)  # later than this, wait for the next day
MAX_WAIT = timedelta(hours=3)


def is_due(now: datetime, last_run: datetime | None) -> bool:
    local = now.astimezone(RUN_AT.tzinfo)
    start = datetime.combine(local.date(), RUN_AT)
    if local < start:
        start = datetime.combine(local.date() - timedelta(days=1), RUN_AT)
    if now - start.astimezone(timezone.utc) > WINDOW:
        return False
    return last_run is None or last_run < start


def time_to_wait(now: datetime) -> timedelta:
    """How long until noon, if it is at most MAX_WAIT away. Otherwise zero."""
    left = datetime.combine(now.astimezone(RUN_AT.tzinfo).date(), RUN_AT) - now
    return left if timedelta(0) < left <= MAX_WAIT else timedelta(0)


if __name__ == "__main__":
    path = Path(sys.argv[1])
    last = datetime.fromisoformat(path.read_text().strip()) if path.exists() else None
    clock.sleep(time_to_wait(datetime.now(timezone.utc)).total_seconds())
    print(str(is_due(datetime.now(timezone.utc), last)).lower())

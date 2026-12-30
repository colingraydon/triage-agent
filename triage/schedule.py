"""Decides whether the daily run is due.

GitHub often starts scheduled workflows hours late, so one cron entry can't hit a
time of day. The workflow wakes up often instead, and the first wake-up after
6pm New York time does the day's run. Uses only the standard library, so that
the check needs no install step.

    python3 -m triage.schedule data/last_run    prints true or false
"""

import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RUN_AT = time(18, 0, tzinfo=ZoneInfo("America/New_York"))
WINDOW = timedelta(hours=12)  # later than this, wait for the next evening


def is_due(now: datetime, last_run: datetime | None) -> bool:
    local = now.astimezone(RUN_AT.tzinfo)
    start = datetime.combine(local.date(), RUN_AT)
    if local < start:
        start = datetime.combine(local.date() - timedelta(days=1), RUN_AT)
    if now - start.astimezone(timezone.utc) > WINDOW:
        return False
    return last_run is None or last_run < start


if __name__ == "__main__":
    path = Path(sys.argv[1])
    last = datetime.fromisoformat(path.read_text().strip()) if path.exists() else None
    print(str(is_due(datetime.now(timezone.utc), last)).lower())

from datetime import datetime, timezone

import pytest

from triage.schedule import is_due


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


@pytest.mark.parametrize("now,last_run,due", [
    ("2026-12-30T22:59", "2026-12-29T23:10", False),  # 5:59pm in winter
    ("2026-12-30T23:00", "2026-12-29T23:10", True),   # 6pm
    ("2026-12-31T04:00", "2026-12-29T23:10", True),   # GitHub was late, past UTC midnight
    ("2026-12-31T06:30", "2026-12-29T23:10", True),   # past New York midnight
    ("2026-12-31T04:00", "2026-12-30T23:10", False),  # already ran this evening
    ("2026-12-30T23:00", "2026-12-30T19:00", True),   # an afternoon manual run doesn't count
    ("2026-12-31T15:00", "2026-12-29T23:10", False),  # missed the evening: wait for the next
    ("2026-12-30T15:00", None, False),                # first ever wake-up, in the morning
    ("2027-07-01T21:59", "2027-06-30T22:05", False),  # 5:59pm in summer
    ("2027-07-01T22:00", "2027-06-30T22:05", True),   # 6pm in summer
])
def test_is_due(now, last_run, due):
    assert is_due(utc(now), last_run and utc(last_run)) is due

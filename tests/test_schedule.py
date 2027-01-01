from datetime import datetime, timedelta, timezone

import pytest

from triage.schedule import is_due, time_to_wait


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


@pytest.mark.parametrize("now,last_run,due", [
    ("2026-12-30T16:59", "2026-12-29T17:10", False),  # 11:59am in winter
    ("2026-12-30T17:00", "2026-12-29T17:10", True),   # noon
    ("2026-12-31T01:36", "2026-12-29T17:10", True),   # GitHub was late, past UTC midnight
    ("2026-12-31T01:36", "2026-12-30T17:10", False),  # already ran today
    ("2026-12-30T17:00", "2026-12-30T14:00", True),   # a manual run in the morning doesn't count
    ("2027-01-01T17:00", "2027-01-01T03:42", True),   # nor does a late one the night before
    ("2026-12-31T09:13", "2026-12-29T17:10", False),  # missed the day: wait for the next
    ("2026-12-30T15:00", None, False),                # first ever wake-up, in the morning
    ("2027-07-01T15:59", "2027-06-30T16:05", False),  # 11:59am in summer
    ("2027-07-01T16:00", "2027-06-30T16:05", True),   # noon in summer
])
def test_is_due(now, last_run, due):
    assert is_due(utc(now), last_run and utc(last_run)) is due


@pytest.mark.parametrize("now,minutes", [
    ("2026-12-31T16:48", 12), ("2026-12-31T14:00", 180), ("2026-12-31T13:59", 0),
    ("2026-12-31T17:00", 0), ("2027-01-01T03:42", 0), ("2027-07-01T15:30", 30),
])
def test_early_wake_up_waits_for_noon(now, minutes):
    assert time_to_wait(utc(now)) == timedelta(minutes=minutes)

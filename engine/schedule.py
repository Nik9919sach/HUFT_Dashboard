"""When should the daily run happen? Pure functions, no clock of their own.

Not started by anything in the app. HUFT's team will connect it on their server (for example
by checking is_due() every few minutes, or by calling run_once at run_time from their own
scheduler). All datetimes are in the same local time zone; India has no daylight saving.
"""
from datetime import datetime, time, timedelta


def next_run_after(now: datetime, run_time: time) -> datetime:
    """The next run time strictly after now."""
    today = datetime.combine(now.date(), run_time)
    return today if today > now else today + timedelta(days=1)


def latest_due_slot(now: datetime, run_time: time) -> datetime:
    """The most recent run time at or before now."""
    today = datetime.combine(now.date(), run_time)
    return today if today <= now else today - timedelta(days=1)


def is_due(now: datetime, last_run_at: datetime | None, run_time: time) -> bool:
    """True when a run should happen now: never run yet, or the last run was before the latest slot.
    A missed day (machine off) is caught up by one run, which loads everything that arrived since."""
    return last_run_at is None or last_run_at < latest_due_slot(now, run_time)

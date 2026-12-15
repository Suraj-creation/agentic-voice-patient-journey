"""Hospital wall-clock <-> UTC helpers.

Doctor availability windows are hospital local wall-clock times (settings.AGENT_TIMEZONE).
Stored/emitted instants (slots, appointments.scheduled_at) are real UTC instants.
"""

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from app.core.config import get_settings


@lru_cache
def hospital_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().AGENT_TIMEZONE)


def as_utc(dt: datetime) -> datetime:
    """Naive datetimes are treated as UTC (SQLite drops tzinfo)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_hospital(dt: datetime) -> datetime:
    return as_utc(dt).astimezone(hospital_tz())


def hospital_local_to_utc(day: date, at: time) -> datetime:
    """Hospital-local date + wall-clock time -> UTC instant."""
    return datetime.combine(day, at.replace(tzinfo=None), tzinfo=hospital_tz()).astimezone(
        timezone.utc
    )


def hospital_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """[start, end) of a hospital-local calendar day as UTC instants."""
    start = hospital_local_to_utc(day, time(0, 0))
    return start, hospital_local_to_utc(day + timedelta(days=1), time(0, 0))


def format_hospital(dt: datetime) -> str:
    """Human text in hospital time, e.g. 'Mon 21 Dec 2026, 2:00 PM IST'."""
    local = to_hospital(dt)
    return (
        f"{local:%a} {local.day} {local:%b %Y}, "
        f"{local.strftime('%I:%M %p').lstrip('0')} {local.tzname()}"
    )

"""
================================================================================
MODULE: Calendar Service
================================================================================
Responsibility:
    The calendar business logic - row serialization and figuring out the
    next occurrence for recurring events. Moved verbatim from app/main.py.

Data flow:
    app.routers.calendar / app.services.push_service (background push
    loop) -> this module -> plain dict / str transforms (no DB access of
    its own)

Depends on:
    - app.models (CalendarEvent)

Exposes:
    _cal_to_dict, _advance_next_due

Project: Zentrion CRM — portfolio/demo project
================================================================================
"""
import calendar as _calendar_mod
import logging
from datetime import datetime, timedelta
from typing import Optional

from app.models import CalendarEvent

logger = logging.getLogger(__name__)


def _cal_to_dict(e: CalendarEvent) -> dict:
    """Turn a `CalendarEvent` ORM row into the dict shape the calendar routes return."""
    return {
        "id": e.id,
        "owner": e.owner or "geral",
        "title": e.title or "",
        "notes": e.notes or "",
        "event_date": e.event_date or "",
        "event_time": e.event_time or "",
        "recurrence": e.recurrence or "once",
        "repeat_value": e.repeat_value or 1,
        "repeat_unit": e.repeat_unit or "days",
        "next_due": e.next_due or "",
        "active": e.active,
        "created_at": e.created_at.isoformat() if e.created_at else "",
    }


def _advance_next_due(recurrence: str, next_due_str: str, repeat_value: int = 1, repeat_unit: str = "days") -> Optional[str]:
    """Figures out when a recurring event should fire next.

    Gets called when someone dismisses a recurring calendar event (not a
    one-off) via `POST /api/calendar/events/{event_id}/dismiss` - we don't
    just delete it, we push next_due forward to the next occurrence so it
    pops up again later.

    Args:
        recurrence: what kind of recurrence this is. If it's "once" (or
            there's no next_due_str yet), there's nothing to advance.
        next_due_str: current due timestamp as "YYYY-MM-DDTHH:MM[:SS]".
        repeat_value: how big the interval is (e.g. 2 for "every 2
            weeks") - clamped to a minimum of 1.
        repeat_unit: one of "seconds", "minutes", "hours", "days",
            "weeks", "months", "years" (case-insensitive). Anything else
            gives you None back.

    Returns:
        The new due timestamp as a string, or None if there's nothing to
        advance (bad input, "once" recurrence, unparseable
        `next_due_str`, unknown unit, etc).

    Notes:
        Months/years are a bit fiddly - e.g. Jan 31 + 1 month can't land
        on Feb 31, so we clamp down to the last real day of that month
        (Feb 28/29) instead of overflowing into March.
    """
    if not next_due_str or recurrence == "once":
        return None
    try:
        # next_due might be stored without seconds
        s = next_due_str if len(next_due_str) >= 16 else next_due_str + ":00"
        dt = datetime.fromisoformat(s)
    except Exception:
        logger.warning("Failed to parse next_due timestamp %r; skipping advancement", next_due_str, exc_info=True)
        return None
    n = max(1, int(repeat_value or 1))
    unit = (repeat_unit or "days").lower()
    if unit == "seconds":
        dt += timedelta(seconds=n)
    elif unit == "minutes":
        dt += timedelta(minutes=n)
    elif unit == "hours":
        dt += timedelta(hours=n)
    elif unit == "days":
        dt += timedelta(days=n)
    elif unit == "weeks":
        dt += timedelta(weeks=n)
    elif unit == "months":
        month = dt.month + n
        year = dt.year + (month - 1) // 12
        month = ((month - 1) % 12) + 1
        last_day = _calendar_mod.monthrange(year, month)[1]
        dt = dt.replace(year=year, month=month, day=min(dt.day, last_day))
    elif unit == "years":
        try:
            dt = dt.replace(year=dt.year + n)
        except ValueError:
            dt = dt.replace(year=dt.year + n, day=28)
    else:
        return None
    return dt.strftime("%Y-%m-%dT%H:%M:%S")

"""Nominal XNYS regular-session research schedule, with explicit UTC boundaries."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def session(day):
    import exchange_calendars as xcals
    calendar = xcals.get_calendar('XNYS', start=day-timedelta(days=7), end=day+timedelta(days=7))
    if not calendar.is_session(day.isoformat()):
        return None
    opening = calendar.session_open(day.isoformat()).to_pydatetime()
    closing = calendar.session_close(day.isoformat()).to_pydatetime()
    return {'date': day.isoformat(), 'calendar': 'XNYS', 'timezone': 'America/New_York',
            'open_utc': opening.isoformat(), 'close_utc': closing.isoformat(),
            'open_new_york': opening.astimezone(ZoneInfo('America/New_York')).isoformat(),
            'open_sao_paulo': opening.astimezone(ZoneInfo('America/Sao_Paulo')).isoformat(),
            'early_close': closing-opening != timedelta(hours=6, minutes=30)}


def parse_utc(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('Timezone-aware timestamps required')
    return result.astimezone(timezone.utc)


def slot_count(start, end, interval):
    import math
    if interval <= 0 or end <= start:
        raise ValueError('Positive interval and duration required')
    return math.ceil((end-start).total_seconds()/interval)

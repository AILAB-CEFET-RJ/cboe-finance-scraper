"""Compatibility session check; explicit NY regular-session calendar, not host time."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from cboe_finance_scraper.collection.calendar import session, parse_utc


def is_valid_time(now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Timezone-aware datetime required')
    window = session(now.astimezone(ZoneInfo('America/New_York')).date())
    return bool(window and parse_utc(window['open_utc']) <= now < parse_utc(window['close_utc']))

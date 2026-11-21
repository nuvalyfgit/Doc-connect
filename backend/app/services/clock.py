from datetime import date, datetime

from app.config import get_settings


def now_local() -> datetime:
    """Current clinic wall-clock time, naive (matches how times are stored)."""
    return datetime.now(get_settings().tz).replace(tzinfo=None, microsecond=0)


def today_local() -> date:
    return now_local().date()

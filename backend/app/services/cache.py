"""Short-lived response cache for the polled endpoints (task P2-15).

The waiting-room TV polls the clinic queue every 5 seconds and the QR check-in page
every 15, and each call recomputes `queue_state()` — three queries plus the median
consult time. One screen is ~48 queries a minute, forever; a hundred clinics with a TV
on the wall is thousands a minute for data that changes when a doctor taps a button.

So the computed response is cached for a few seconds and, more importantly, the key is
invalidated the moment the queue actually changes. That combination means a TV is never
more than a moment behind the doctor, and the database is not asked the same question
forty times between two button presses.

Deliberately not used for the doctor's own queue view: they tap "call next" and expect
the screen to reflect it, and a few seconds of staleness there would feel broken.

Falls back to no caching when Redis is absent, so development and the test suite always
see live data.
"""

import json
import logging
from datetime import date

from app.config import get_settings

log = logging.getLogger("docconnect.cache")
settings = get_settings()

# Short enough that a missed invalidation is invisible, long enough to collapse a
# burst of pollers into one query.
QUEUE_TTL_SECONDS = 5


async def _client():
    """Reuses the rate limiter's connection rather than opening a second pool."""
    from app.services.ratelimit import _get_redis

    return await _get_redis()


def queue_key(practice_id: int, day: date) -> str:
    return f"cache:queue:{practice_id}:{day.isoformat()}"


async def get_json(key: str):
    """The cached value, or None. Never raises: a cache miss and a broken cache should
    behave identically."""
    client = await _client()
    if client is None:
        return None
    try:
        raw = await client.get(key)
        return json.loads(raw) if raw else None
    except Exception as e:
        log.warning("cache read failed for %s: %s", key, e)
        return None


async def set_json(key: str, value, ttl: int = QUEUE_TTL_SECONDS) -> None:
    client = await _client()
    if client is None:
        return
    try:
        await client.set(key, json.dumps(value, default=str), ex=ttl)
    except Exception as e:
        log.warning("cache write failed for %s: %s", key, e)


async def invalidate(*keys: str) -> None:
    """Drop keys after a change. Called from the write paths, so a doctor's action
    shows on the waiting-room screen immediately rather than within the TTL."""
    client = await _client()
    if client is None or not keys:
        return
    try:
        await client.delete(*keys)
    except Exception as e:
        log.warning("cache invalidation failed for %s: %s", keys, e)


async def invalidate_queue(practice_id: int, day: date) -> None:
    await invalidate(queue_key(practice_id, day))


def etag_for(value) -> str:
    """A weak ETag over the response body.

    Lets a poller that already has this exact state get a 304 with no body. It does not
    save the query — the cache above does that — but it saves sending the payload to
    every TV every few seconds, which on a clinic's connection is the part they notice.
    """
    import hashlib

    digest = hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:32]
    return f'W/"{digest}"'

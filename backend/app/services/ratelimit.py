"""Fixed-window rate limiting (tasks P0-08, P0-29).

Backed by Redis when REDIS_URL is set, so the limit is shared by every instance.
Without Redis it falls back to an in-process counter, which is only correct while the
app runs as a single instance — true today, and tracked as task P1-13.

The window is fixed rather than sliding: a caller can in principle get 2x the limit
across a window boundary. That is an acceptable trade for a counter this cheap, because
the purpose is to stop credential stuffing and scraping, not to meter precisely.
"""

import asyncio
import logging
import time
from dataclasses import dataclass

from app.config import get_settings

log = logging.getLogger("docconnect.ratelimit")
settings = get_settings()

_redis = None
_redis_tried = False
# key -> (count, window_expiry). Fallback only.
_local: dict[str, tuple[int, float]] = {}
_local_lock = asyncio.Lock()


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    remaining: int
    retry_after: int  # seconds, 0 when allowed


async def _get_redis():
    """Connect lazily and only once. A Redis that is down must not take the API with
    it, so a failure here degrades to the in-process counter."""
    global _redis, _redis_tried
    if _redis is not None or _redis_tried:
        return _redis
    _redis_tried = True
    if not settings.redis_url:
        return None
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, decode_responses=True)
        await client.ping()
        _redis = client
        log.info("rate limiting is using Redis")
    except Exception as e:  # unreachable, wrong URL, package missing
        log.warning("rate limiting falling back to in-process counters: %s", e)
        _redis = None
    return _redis


async def _hit_local(key: str, limit: int, window: int) -> Verdict:
    now = time.monotonic()
    async with _local_lock:
        count, expiry = _local.get(key, (0, 0.0))
        if now >= expiry:
            count, expiry = 0, now + window
        count += 1
        _local[key] = (count, expiry)
        if len(_local) > 10_000:  # keep the fallback from growing without bound
            for k, (_, exp) in list(_local.items()):
                if now >= exp:
                    _local.pop(k, None)
    retry = max(1, int(expiry - now))
    return Verdict(count <= limit, max(0, limit - count), 0 if count <= limit else retry)


async def hit(key: str, limit: int, window_seconds: int) -> Verdict:
    """Count one request against `key`. Never raises."""
    if not settings.rate_limit_enabled:
        return Verdict(True, limit, 0)
    client = await _get_redis()
    if client is None:
        return await _hit_local(key, limit, window_seconds)
    try:
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.ttl(key)
        count, ttl = await pipe.execute()
        if count == 1 or ttl < 0:
            await client.expire(key, window_seconds)
            ttl = window_seconds
        allowed = count <= limit
        return Verdict(allowed, max(0, limit - count), 0 if allowed else max(1, int(ttl)))
    except Exception as e:
        log.warning("Redis rate-limit check failed, using in-process counter: %s", e)
        return await _hit_local(key, limit, window_seconds)


async def reset(key: str) -> None:
    """Clear a counter. Used after a successful login so one bad typo followed by a
    correct password does not count against the user."""
    client = await _get_redis()
    if client is not None:
        try:
            await client.delete(key)
            return
        except Exception as e:
            # Not fatal: the counter expires on its own, so the worst case is that the
            # user keeps a few spent attempts against them until the window rolls.
            log.warning("could not clear rate-limit key %s: %s", key, e)
    async with _local_lock:
        _local.pop(key, None)


def login_key(portal: str, identity: str, ip: str | None) -> str:
    """Keyed on identity AND client IP.

    Identity alone would let an attacker lock a known victim out of their own account
    by failing logins on purpose; IP alone would let one attacker cycle through many
    accounts, and would punish everyone behind a shared NAT.
    """
    return f"rl:login:{portal}:{identity.strip().lower()}:{ip or 'unknown'}"


def limit(name: str, times: int, seconds: int):
    """A per-IP rate limit usable as a FastAPI dependency (task P0-29).

        @router.get("/doctors", dependencies=[Depends(limit("search", 120, 60))])

    Keyed on client IP only, because these endpoints are reachable without signing in.
    Behind a shared NAT that means neighbours share a budget, so the limits are set
    well above what a person browsing could reach.
    """
    from fastapi import HTTPException, Request

    async def dependency(request: Request) -> None:
        from app.services.audit import client_ip

        ip = client_ip.get() or (request.client.host if request.client else "unknown")
        verdict = await hit(f"rl:{name}:{ip}", times, seconds)
        if not verdict.allowed:
            raise HTTPException(
                429,
                "Too many requests. Please slow down and try again shortly.",
                headers={"Retry-After": str(verdict.retry_after)},
            )

    return dependency

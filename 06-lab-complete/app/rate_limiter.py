"""
Rate limiting (tiêu chí 7) — Sliding window 60 giây lưu trong Redis Sorted Set.
"""
import hashlib
import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("agent.rate_limiter")

WINDOW_SECONDS = 60
_memory_windows: dict[str, deque[float]] = defaultdict(deque)

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call("ZREMRANGEBYSCORE", key, "-inf", now - window)
local count = redis.call("ZCARD", key)
if count >= limit then
  local oldest = redis.call("ZRANGE", key, 0, 0, "WITHSCORES")
  local retry_after = window
  if oldest[2] ~= nil then
    retry_after = math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
  end
  return {0, count, retry_after}
end

redis.call("ZADD", key, now, member)
redis.call("EXPIRE", key, math.ceil(window))
return {1, count + 1, 0}
"""


def _rate_limit_key(api_key: str) -> str:
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    return f"ratelimit:{digest}"


def _raise_429(limit: int, retry_after: int) -> None:
    raise HTTPException(
        status_code=429,
        detail={
            "error": "Rate limit exceeded",
            "limit": limit,
            "window_seconds": WINDOW_SECONDS,
            "retry_after_seconds": retry_after,
        },
        headers={
            "Retry-After": str(retry_after),
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": "0",
        },
    )


def check_rate_limit(key: str) -> None:
    """Kiểm tra giới hạn RATE_LIMIT_PER_MINUTE trong 60s; vượt -> HTTP 429."""
    limit = settings.rate_limit_per_minute
    if limit <= 0:
        _raise_429(limit, WINDOW_SECONDS)

    now = time.time()
    redis_key = _rate_limit_key(key)
    client = get_redis()

    if client is not None:
        try:
            member = f"{now}:{uuid.uuid4().hex}"
            allowed, _, retry_after = client.eval(
                _SLIDING_WINDOW_LUA,
                1,
                redis_key,
                str(now),
                str(WINDOW_SECONDS),
                str(limit),
                member,
            )
            if int(allowed) == 0:
                _raise_429(limit, int(retry_after))
            return
        except RedisError as exc:
            logger.error({"event": "redis_rate_limit_error", "error": type(exc).__name__})
            raise HTTPException(status_code=503, detail="Rate limiter unavailable")

    # Fallback khi chưa cấu hình REDIS_URL (ví dụ chạy test nhanh local không Redis)
    window = _memory_windows[redis_key]
    cutoff = now - WINDOW_SECONDS
    while window and window[0] <= cutoff:
        window.popleft()
    if len(window) >= limit:
        retry_after = max(1, int(window[0] + WINDOW_SECONDS - now) + 1)
        _raise_429(limit, retry_after)
    window.append(now)

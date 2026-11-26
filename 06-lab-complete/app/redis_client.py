"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

Không ping Redis lúc import để app vẫn khởi động được khi Redis chưa sẵn sàng.
"""
from __future__ import annotations

from typing import Optional
import redis

from app.config import settings

_client: Optional[redis.Redis] = None


def get_redis() -> Optional[redis.Redis]:
    """Khởi tạo lazy client Redis từ REDIS_URL; trả None nếu chưa cấu hình."""
    global _client
    if not settings.redis_url:
        return None
    if _client is None:
        _client = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
    return _client


def redis_healthy() -> bool:
    """Ping Redis cho /ready; trả False nếu chưa cấu hình hoặc mất kết nối."""
    client = get_redis()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:
        return False


def close_redis() -> None:
    """Đóng kết nối Redis khi shutdown."""
    global _client
    if _client is not None:
        try:
            _client.close()
        except Exception:
            pass
        _client = None

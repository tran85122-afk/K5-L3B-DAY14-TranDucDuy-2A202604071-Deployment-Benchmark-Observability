"""
Cost guard (tiêu chí 8) — Theo dõi chi phí LLM theo ngày và tháng trong Redis.
"""
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("agent.cost_guard")

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_memory_costs: dict[str, float] = {}


def estimate_tokens(text: str) -> int:
    """Ước lượng số token từ độ dài text."""
    return max(1, len(text.split()) * 2)


def _period_keys() -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    return (
        f"cost:daily:{now.strftime('%Y-%m-%d')}",
        f"cost:monthly:{now.strftime('%Y-%m')}",
    )


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget -> raise HTTPException(402)."""
    daily_key, monthly_key = _period_keys()
    client = get_redis()

    if client is not None:
        try:
            daily_raw, monthly_raw = client.mget(daily_key, monthly_key)
            daily_used = float(daily_raw or 0.0)
            monthly_used = float(monthly_raw or 0.0)
        except RedisError as exc:
            logger.error({"event": "redis_cost_check_error", "error": type(exc).__name__})
            raise HTTPException(status_code=503, detail="Cost guard unavailable")
    else:
        daily_used = _memory_costs.get(daily_key, 0.0)
        monthly_used = _memory_costs.get(monthly_key, 0.0)

    if daily_used >= settings.daily_budget_usd or monthly_used >= settings.monthly_budget_usd:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Budget exceeded",
                "daily_used_usd": round(daily_used, 6),
                "daily_budget_usd": settings.daily_budget_usd,
                "monthly_used_usd": round(monthly_used, 6),
                "monthly_budget_usd": settings.monthly_budget_usd,
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí vào tổng và trả về chi phí request."""
    cost = (input_tokens / 1000.0) * PRICE_INPUT_PER_1K + (
        output_tokens / 1000.0
    ) * PRICE_OUTPUT_PER_1K

    daily_key, monthly_key = _period_keys()
    client = get_redis()

    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.incrbyfloat(daily_key, cost)
            pipe.expire(daily_key, 2 * 86400)
            pipe.incrbyfloat(monthly_key, cost)
            pipe.expire(monthly_key, 32 * 86400)
            pipe.execute()
        except RedisError as exc:
            logger.error({"event": "redis_cost_record_error", "error": type(exc).__name__})
    else:
        _memory_costs[daily_key] = _memory_costs.get(daily_key, 0.0) + cost
        _memory_costs[monthly_key] = _memory_costs.get(monthly_key, 0.0) + cost

    return cost

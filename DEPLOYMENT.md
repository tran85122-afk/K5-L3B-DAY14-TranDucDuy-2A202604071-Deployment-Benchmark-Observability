# Deployment Information

## Public URL
https://agent-production-45456a37.up.railway.app

## Platform
Railway (`day14-production-agent` — service `agent` + `Redis`, deploy từ `06-lab-complete/` qua `railway.toml` + `Dockerfile`)

## Test Commands

### Health Check & Readiness
```bash
BASE="https://agent-production-45456a37.up.railway.app"
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"   # Expected: 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"    # Expected: 200
```

### API Test (with authentication)
```bash
# Thiếu key -> 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -d '{"question":"Hello"}'

# Có key -> 200
curl -sS -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' \
  -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'
```

## Environment Variables Set
- `PORT` (Railway cấp tự động)
- `REDIS_URL` (`${{Redis.REDIS_URL}}` — trỏ tới service `Redis` trong cùng project Railway)
- `AGENT_API_KEY` (đặt trên Railway, không lưu trong code/Git)
- `ENVIRONMENT=production`
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `MONTHLY_BUDGET_USD=10.0`
- `LOG_LEVEL=INFO`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)

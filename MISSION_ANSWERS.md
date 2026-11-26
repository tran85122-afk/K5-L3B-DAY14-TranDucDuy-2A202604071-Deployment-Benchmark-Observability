# Day 14 Lab — Mission Answers

---

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns phát hiện trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secrets trong source code** (dòng 17–18): `OPENAI_API_KEY = "sk-hardcoded-fake-key-never-do-this"` và `DATABASE_URL = "postgresql://admin:password123@localhost:5432/mydb"`. Nếu push lên GitHub public sẽ lộ ngay thông tin nhạy cảm.
2. **Không quản lý cấu hình theo môi trường (12-Factor)** (dòng 21–22): `DEBUG = True`, `MAX_TOKENS = 500` viết cứng trong code, không đọc từ biến môi trường nên không đổi được giữa dev/staging/production.
3. **Dùng `print()` và làm lộ secret ra log** (dòng 33–38): in plain text thay vì structured JSON logging, đặc biệt dòng 34 in thẳng `OPENAI_API_KEY` ra stdout.
4. **Không có endpoint health check / readiness** (dòng 42–43): thiếu `GET /health` và `GET /ready` nên nền tảng cloud hoặc load balancer không biết container còn sống hay đã sẵn sàng nhận traffic.
5. **Hardcode `host="localhost"`, `port=8000` và `reload=True`** (dòng 49–54): bind `localhost` khiến container không nhận kết nối từ bên ngoài, port cố định không đọc biến `PORT` do cloud cấp, và bật `reload=True` gây tốn tài nguyên / mất ổn định trên production.
6. **Không xử lý graceful shutdown** và không có `lifespan` để dọn kết nối khi container nhận `SIGTERM`.

### Exercise 1.2: Kết quả chạy bản `develop`

```bash
curl -i -X POST "http://127.0.0.1:8000/ask?question=Hello"
```

```http
HTTP/1.1 200 OK
date: Thu, 26 Nov 2026 07:50:43 GMT
server: uvicorn
content-length: 126
content-type: application/json

{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

*(Lưu ý: bản `develop` nhận `question` qua query parameter, trong khi bản `production` nhận JSON body `{"question": "Hello"}`.)*

### Exercise 1.3: So sánh `develop/app.py` vs `production/app.py`

| Feature | Develop (`develop/app.py`) | Production (`production/app.py` & `config.py`) | Tại sao quan trọng? |
|---|---|---|---|
| **Config & Secrets** | Hardcode `OPENAI_API_KEY`, `DATABASE_URL`, `DEBUG = True` (dòng 17–22) | Đọc từ biến môi trường qua `Settings` (`os.getenv(...)`) + `.validate()` fail-fast khi thiếu `AGENT_API_KEY` ở production (`config.py` dòng 14–50) | Tách biệt code và config theo chuẩn 12-Factor, đổi cấu hình theo môi trường không cần sửa code, tránh lộ secret lên Git |
| **Host & Port** | `host="localhost"`, `port=8000`, `reload=True` (dòng 51–53) | `host="0.0.0.0"`, `port=settings.port` (từ `PORT`), `reload=settings.debug` (dòng 196–198) | Cloud/container yêu cầu bind `0.0.0.0` và lắng nghe đúng cổng `PORT` do platform cấp |
| **Health & Readiness** | Không có | `GET /health` (liveness, dòng 135–149) và `GET /ready` (readiness, trả 503 nếu chưa sẵn sàng, dòng 152–161) | Platform dựa vào `/health` để restart container lỗi và `/ready` để dừng gửi traffic khi app chưa khởi động xong hoặc đang tắt |
| **Logging** | `print(f"[DEBUG] ...")`, log cả API key (dòng 33–38) | `logging` định dạng JSON (`{"time":...,"level":...,"msg":...}` + `json.dumps` ở dòng 28–31, 49–55, 111–122), không log secret | Log JSON giúp hệ thống tập trung log (Loki, Cloud Logging, Datadog) parse, filter và tạo alert chính xác |
| **Shutdown** | Tắt đột ngột, không dọn dẹp | `lifespan` đặt `is_ready = False` khi shutdown (dòng 39–68) + `signal.signal(signal.SIGTERM, handle_sigterm)` (dòng 180–189) | Tránh cắt ngang request đang xử lý (in-flight) và giúp đóng connection sạch sẽ khi deploy bản mới |
| **CORS & Input** | Không cấu hình CORS, `question` là query param | `CORSMiddleware` dùng `settings.allowed_origins` + validate `question` trong JSON body (422 nếu rỗng, dòng 77–82, 102–108) | Bảo vệ trình duyệt/domain gọi API và kiểm soát dữ liệu đầu vào chặt chẽ |

Kết quả test bản `production`:
- `GET /health` → `200 OK`: `{"status":"ok","uptime_seconds":0.2,"version":"1.0.0","environment":"staging","timestamp":"2026-11-26T07:50:46.000010+00:00"}`
- `GET /ready` → `200 OK`: `{"ready":true}`
- `POST /ask` (`{"question":"Hello"}`) → `200 OK`: `{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","model":"gpt-4o-mini"}`

---

## Part 2: Docker

### Exercise 2.1: Trả lời câu hỏi về `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (bản đầy đủ trên Debian kèm compiler/tools, kích thước ~1 GB).
2. **Working directory:** `/app` (thiết lập qua `WORKDIR /app`).
3. **Tại sao `COPY requirements.txt` trước `COPY app.py`:** Để tận dụng **Docker layer cache**. Khi chỉ sửa code (`app.py`) mà không đổi `requirements.txt`, Docker tái sử dụng layer `RUN pip install` đã cache, không phải tải và cài lại thư viện mỗi lần build.
4. **CMD vs ENTRYPOINT khác nhau thế nào:** `ENTRYPOINT` định nghĩa lệnh thực thi cố định của container, còn `CMD` cung cấp lệnh/tham số mặc định và có thể bị ghi đè dễ dàng ở cuối lệnh `docker run <image> <cmd_mới>`.

### Exercise 2.2: Kết quả build và chạy `my-agent:develop`

```bash
docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
docker run -d --name part2-dev-test -p 18000:8000 my-agent:develop
```

- `GET /health` → `200 OK`: `{"status":"ok","uptime_seconds":0.6,"container":true}`
- `POST /ask?question=What%20is%20Docker%3F` → `200 OK`: `{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}`

### Exercise 2.3: So sánh kích thước image (đo thực tế bằng `docker images`)

| Image | Kiến trúc Dockerfile | Kích thước đo được |
|---|---|---:|
| `my-agent:develop` | Single-stage `python:3.11` | **1.67 GB** (~1,670 MB) |
| `my-agent:advanced` | Multi-stage `python:3.11-slim` (`builder` + `runtime`, non-root `appuser`) | **240 MB** |
| **Chênh lệch** | | **Giảm 1,430 MB (≈ 85.6%)** |

**Giải thích:** Stage 1 (`builder`) cài `gcc`, `libpq-dev` và build package vào `/root/.local`. Stage 2 (`runtime`) xuất phát từ `python:3.11-slim` sạch, chỉ `COPY --from=builder /root/.local /home/appuser/.local` và source code cần chạy — bỏ toàn bộ trình biên dịch, header và cache cài đặt nên image nhẹ hơn 85.6% và giảm bề mặt tấn công (kết hợp chạy bằng user non-root `appuser`).

### Exercise 2.4: Kiến trúc Docker Compose (`02-docker/production/docker-compose.yml`) và kết quả test qua Nginx

```text
Client
  │  (HTTP :80 / :443)
  ▼
Nginx (nginx:alpine) ──[network: internal]──▶ Agent (FastAPI :8000, runtime stage)
                                                 ├──▶ Redis (redis:7-alpine :6379, redis_data volume)
                                                 └──▶ Qdrant (qdrant/qdrant:v1.9.0 :6333, qdrant_data volume)
```

- Các service khởi chạy: `qdrant` (healthy), `redis` (healthy), `agent` (`depends_on` redis & qdrant healthy), `nginx`.
- Giao tiếp qua mạng Docker bridge nội bộ `internal` bằng tên service (`REDIS_URL=redis://redis:6379/0`, `QDRANT_URL=http://qdrant:6333`). Chỉ Nginx mở port ra host (`80`, `443`).
- Kết quả test qua Nginx:
  - `GET http://127.0.0.1/health` → `200 OK` (`Server: nginx`, security headers `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`): `{"status":"ok","uptime_seconds":17.5,"version":"2.0.0",...}`
  - `POST http://127.0.0.1/ask` (`{"question":"Explain microservices"}`) → `200 OK`: `{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}`

---

## Part 3: Cloud Deployment

### Exercise 3.1 / 3.2: Deploy Agent Part 6 lên Cloud & so sánh `railway.toml` vs `render.yaml`

- **Public URL (Railway):** https://agent-production-45456a37.up.railway.app
- **Platform & cấu hình:** Deploy thư mục `06-lab-complete/` lên Railway (service `agent` + database `Redis`, biến `REDIS_URL=${{Redis.REDIS_URL}}`, `AGENT_API_KEY`, `ENVIRONMENT=production`).
- **Kết quả kiểm tra 4 lệnh CP6:**
  - `GET /health` → `200` (`{"status":"ok","environment":"production","uptime_seconds":13.29}`)
  - `GET /ready` → `200` (`{"status":"ready","redis":"ok"}`)
  - `POST /ask` (không có `X-API-Key`) → `401` (`{"detail":"Invalid or missing API key"}`)
  - `POST /ask` (có `X-API-Key`) → `200` (`{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock)...","usage":{"input_tokens":2,"output_tokens":34,"cost_usd":2.1e-05}}`)
- **Screenshots:** [dashboard.png](screenshots/dashboard.png), [running.png](screenshots/running.png), [test.png](screenshots/test.png)

**So sánh `railway.toml` và `render.yaml`:**

| Tiêu chí | `railway.toml` | `render.yaml` (Render Blueprint) |
|---|---|---|
| **Phạm vi mô tả (IaC)** | Chủ yếu cấu hình build & deploy cho **1 service** (`[build]`, `[deploy]`), tài nguyên phụ thuộc (như Redis) và env vars thường tạo trên Railway Dashboard/CLI. | Định nghĩa **nhiều service/tài nguyên** trong cùng một file (`services:`, web service, database/Redis, env vars). |
| **Build & Runtime** | Hỗ trợ `builder = "DOCKERFILE"` (hoặc Nixpacks/Railpack), dùng `CMD` trong Dockerfile hoặc `startCommand`. | Khai báo trực tiếp `runtime: docker` (hoặc `python`), `dockerfilePath`, `plan: free`, `autoDeploy: true`. |
| **Health check & Restart** | `healthcheckPath = "/health"`, `healthcheckTimeout = 30`, `restartPolicyType = "ON_FAILURE"`. | `healthCheckPath: /health`. |
| **Quản lý Secret** | Đặt qua CLI (`railway variables set`) hoặc Dashboard, không khai báo secret trong `railway.toml`. | Khai báo key trực tiếp trong `envVars` bằng `generateValue: true` (tự sinh random) hoặc `sync: false` (nhập tay trên Dashboard) để không lộ giá trị vào Git. |

### Exercise 3.3: Mô tả pipeline CI/CD Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Pipeline trong `cloudbuild.yaml` gồm 4 bước chạy tuần tự qua `waitFor`:
1. **`test`:** Dùng container `python:3.11-slim` cài `requirements.txt` + `pytest` và chạy `pytest tests/` để chặn code lỗi trước khi đóng gói.
2. **`build`:** Build Docker image từ repo với 2 tag (`$COMMIT_SHA` và `latest`), tận dụng `--cache-from=...:latest`.
3. **`push`:** Đẩy cả 2 tag image lên Google Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **`deploy`:** Gọi `gcloud run deploy` triển khai lên Cloud Run (`asia-southeast1`), mở public `--allow-unauthenticated`, giữ `--min-instances=1` (tránh cold start), giới hạn `--max-instances=10`, cấu hình RAM `512Mi` / `1 CPU`, inject env `ENVIRONMENT=production` và lấy secret `OPENAI_API_KEY` từ Secret Manager. File `service.yaml` định nghĩa cấu hình Knative tương đương dạng declarative kèm `livenessProbe` (`/health`) và `startupProbe` (`/ready`).

---

## Part 4: API Security

### Exercise 4.1: API Key Authentication (`04-api-gateway/develop/app.py`)

- **Kiểm tra ở đâu:** Trong dependency `verify_api_key` dùng `APIKeyHeader(name="X-API-Key", auto_error=False)`, được gắn vào `POST /ask` qua `_key: str = Depends(verify_api_key)`.
- **Khi sai/thiếu key:** Thiếu header trả `401 Unauthorized`, sai key trong `develop/app.py` trả `403 Forbidden` (lưu ý ở Part 6 chuẩn hóa về `401` cho cả thiếu và sai key theo rubric).
- **Cách rotate key:** Đọc `AGENT_API_KEY` từ env var nên không cần sửa code — chỉ cập nhật giá trị biến môi trường trên server/cloud và restart/redeploy; thực tế production nên hỗ trợ danh sách key cũ + mới trong giai đoạn chuyển tiếp trước khi thu hồi key cũ.

Kết quả chạy thử:
```text
-- No key --
HTTP 401
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

-- Wrong key --
HTTP 403
{"detail":"Invalid API key."}

-- Valid key --
HTTP 200
{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

### Exercise 4.2 & 4.3: JWT Authentication & Rate Limiting (`04-api-gateway/production/`)

- **Thuật toán Rate Limiting:** `Sliding Window Counter` (`rate_limiter.py`), lưu `deque` các timestamp request trong cửa sổ `window_seconds = 60`.
- **Giới hạn:** Tài khoản role `user` (`student` / `demo123`) bị giới hạn **10 requests/phút** (`rate_limiter_user`), còn role `admin` (`teacher` / `teach456`) là **100 requests/phút** (`rate_limiter_admin`). Có thể bypass/nâng hạn mức cho admin bằng kiểm tra `role == "admin"` ở `app.py` dòng 141.

Kết quả test thực tế (đã che JWT token):
```text
POST /auth/token -> HTTP 200, token_type=bearer, token=<REDACTED_eyJhbGci...>
-- No token --
HTTP 401
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

-- Burst 11 requests với token của student --
Req  1 -> HTTP 200
Req  2 -> HTTP 200
Req  3 -> HTTP 200
Req  4 -> HTTP 200
Req  5 -> HTTP 200
Req  6 -> HTTP 200
Req  7 -> HTTP 200
Req  8 -> HTTP 200
Req  9 -> HTTP 200
Req 10 -> HTTP 200
Req 11 -> HTTP 429
Retry-After: 57
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":57}}
```

### Exercise 4.4: Cách triển khai Cost Guard

- **Tại sao cần cả Rate Limit và Cost Guard:** Rate limit kiểm soát **tốc độ** (request/phút) để chống spam/DDoS, nhưng không chặn được user gửi câu hỏi/output rất dài làm tốn nhiều token trong ngày/tháng. Cost Guard kiểm soát **ngân sách tiền (USD)** dựa trên `input_tokens` và `output_tokens`.
- **Cơ chế hoạt động:**
  1. **Trước khi gọi LLM (`check_budget()`):** Đọc tổng chi phí đã dùng trong Redis (hoặc store theo ngày/tháng). Nếu vượt ngưỡng (`DAILY_BUDGET_USD` / `MONTHLY_BUDGET_USD`), trả ngay HTTP `402 Payment Required` (không gọi LLM để tránh phát sinh thêm chi phí).
  2. **Sau khi gọi LLM (`record_cost()`):** Tính chi phí theo đơn giá token (`input_tokens/1000 * PRICE_INPUT + output_tokens/1000 * PRICE_OUTPUT`) rồi cộng dồn nguyên tử vào Redis bằng `INCRBYFLOAT` kèm `EXPIRE` tự reset qua chu kỳ ngày/tháng.
- Kết quả `/me/usage` sau 10 request ở Part 4:
  `{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":40,"output_tokens":308,"cost_usd":0.000191,"budget_usd":1.0,"budget_remaining_usd":0.999809,"budget_used_pct":0.0}`

---

## Part 5: Scaling & Reliability

### Exercise 5.1 & 5.2: Health Check, Readiness & Graceful Shutdown (`05-scaling-reliability/develop/app.py`)

- **Phân biệt `/health` và `/ready`:**
  - `GET /health` (**Liveness probe**): kiểm tra process còn sống không. Nếu fail, orchestrator/platform sẽ **restart** container. Trong Part 6, `/health` phải luôn trả `200` kể cả khi Redis mất kết nối để tránh restart vòng lặp vô ích.
  - `GET /ready` (**Readiness probe**): kiểm tra app đã sẵn sàng phục vụ traffic chưa (ví dụ ping Redis thành công, không ở trạng thái shutdown). Nếu fail, trả `503` để load balancer ngừng điều hướng request mới vào instance này (nhưng không restart container).
- **Graceful Shutdown:** Khi nhận `SIGTERM` (lúc `docker stop` hoặc deploy bản mới), uvicorn chuyển trạng thái ngừng nhận kết nối mới, chờ các request in-flight xử lý xong (`200 OK`), chạy phần cleanup trong `lifespan` (đóng Redis connection), rồi thoát với `exit code 0`. Nếu đăng ký `signal.signal(signal.SIGTERM, ...)` riêng thì bắt buộc phải gọi lại handler trước đó của uvicorn.

Kết quả test bản `develop`:
- `GET /health` → `200 OK`: `{"status":"ok","uptime_seconds":1.3,"version":"1.0.0","environment":"development",...}`
- `GET /ready` → `200 OK`: `{"ready":true,"in_flight_requests":1}`
- `POST /ask?question=hello` → `200 OK`

### Exercise 5.3–5.5: Stateless Architecture & Scaling (`05-scaling-reliability/production/`)

- **Vì sao state trong RAM bị lỗi khi scale:** Khi Nginx round-robin giữa nhiều instance (`agent-1`, `agent-2`, `agent-3`), request 1 lưu hội thoại vào RAM của `agent-1` nhưng request 2 lại rơi vào `agent-2` sẽ bị mất lịch sử hoặc sai bộ đếm rate limit.
- **Giải pháp:** Lưu toàn bộ session/history, rate limit và budget vào **Redis** dùng chung.

Kết quả chạy `docker compose -p k5-day14-scaling up -d --build --scale agent=3` và `python test_stateless.py`:

```text
Session ID: 362129d7-9237-436e-96d0-e87032b8bf69

Request 1: [instance-446bde]
Request 2: [instance-cc76bc]
Request 3: [instance-446bde]
Request 4: [instance-e09e66]
Request 5: [instance-cc76bc]

Total requests: 5
Instances used: {'instance-e09e66', 'instance-446bde', 'instance-cc76bc'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

Nginx đã điều phối 5 request qua cả 3 container (`agent-1`, `agent-2`, `agent-3`) nhưng toàn bộ 10 message (5 lượt hỏi-đáp) vẫn được giữ nguyên vẹn nhờ lưu trong Redis.

---

## Part 6: Final Project (`06-lab-complete/`)

Đã hoàn thiện toàn bộ `TODO` trong `06-lab-complete/` (`app/config.py`, `app/redis_client.py`, `app/auth.py`, `app/rate_limiter.py`, `app/cost_guard.py`, `app/main.py`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `.env.example`, `railway.toml`, `render.yaml`) và chạy kiểm tra đầy đủ trong WSL2 Ubuntu-24.04 (`posix`, Docker `29.1.3`).

Output thực tế của `python check_production_ready.py --public-url https://agent-production-45456a37.up.railway.app`:
- Docker image size: **69 MB** (< 500 MB)
- `docker stop`: **exit code 0, 1.3s** (< 10s)
- Structured logs: **17 dòng JSON hợp lệ**
- Public URL check: `✅ Public URL: GET https://agent-production-45456a37.up.railway.app/health → 200`

```text
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 44/44 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

---

## AI Log

- **Mục đích sử dụng AI:**
  1. Hỏi và rà soát yêu cầu chấm tự động trong `06-lab-complete/check_production_ready.py`, quy chuẩn K5 trong `README.md` / `CHECKPOINTS.md` / `RUBRIC.md`, và thiết kế các module trong `06-lab-complete/` (Lua script sliding window Redis cho rate limit, dual daily/monthly cost guard trên Redis, JSON log formatter, multi-stage non-root Dockerfile, `railway.toml` và `render.yaml`).
  2. Hướng dẫn thiết lập môi trường WSL2 Ubuntu-24.04 kèm Docker Engine 29.1.3 để chạy test SIGTERM/Docker build không cần Docker Desktop nặng.
  3. Hỗ trợ tổng hợp cấu trúc câu trả lời từ output chạy thật.
- **Tự kiểm tra và chỉnh sửa:**
  - Chạy trực tiếp `check_production_ready.py` trên WSL2 và xác nhận đạt `PASS 12/12 (44/44 checks passed)`.
  - Tự chạy và đối chiếu HTTP status/response của Part 1, Part 2 (`my-agent:develop` 1.67 GB vs `my-agent:advanced` 240 MB), Part 4 (401/403/200/429), Part 5 (`--scale agent=3` + `test_stateless.py`), và toàn bộ JSON report ở Part 7 Bước 1.
  - Rà soát không để lộ secret, `.env`, email hay số điện thoại trong repo.

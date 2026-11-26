# Benchmark & Observability Report — Day 14

> Mọi con số dưới đây được đo trực tiếp từ các file trong `reports/`, `benchmark-results/` và các phiên chạy stack Observability ngày 2026-11-26.

**Họ tên:** Trần Đức Duy (MSSV: `2A202604071`)  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows 11 + WSL2 Ubuntu 24.04 (Python 3.12, Docker Engine 29.1.3)

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | `< 500 ms` | Khớp cấu hình mặc định `--slo-p95-ms 500` của `load_test.py`; đảm bảo 95% người dùng nhận phản hồi dưới 0.5 giây ở chế độ bình thường (`MOCK_LATENCY_MS=120`, retrieval ~20ms) |
| Error rate `/ask` | `< 2.0 %` | Khớp `--slo-error-rate 0.02`; mock LLM có ~1% lỗi upstream ngẫu nhiên (`MOCK_ERROR_RATE=0.01`), error budget 2% cho phép dung sai lỗi thoáng qua nhưng vẫn cảnh báo sớm nếu vượt ngưỡng |
| Accuracy trên golden dataset | `≥ 85 %` | Đảm bảo agent trả lời đúng hầu hết câu hỏi cốt lõi trước khi merge PR (theo chuẩn quality gate trong Exercise 7.3) |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.05 | 201.9 | 247.1 | 1701.7 | 0.33% | ✅ PASS |
| 10 | 38.04 | 187.5 | 231.1 | 1699.8 | 0.67% | ✅ PASS |
| 50 | 108.73 | 206.0 | 376.6 | 1707.6 | 2.33% | ❌ FAIL (error rate > 2.0%) |
| 100 | 62.78 | 518.8 | 3909.7 | 4333.9 | 1.00% | ❌ FAIL (p95 > 500ms) |

**Nhận xét:** RPS có tăng tuyến tính theo concurrency không? Vì sao?

RPS **không tăng tuyến tính mãi**. Từ concurrency `1 → 10 → 50`, RPS tăng mạnh (`4.05 → 38.04 → 108.73 req/s`) nhờ I/O async xử lý song song tốt khi chưa bão hòa. Nhưng đến concurrency `100`, RPS lại **tụt xuống `62.78 req/s`** và latency tăng vọt (`p50 = 518.8 ms`, `p95 = 3909.7 ms`) do chỉ có 1 process uvicorn/event-loop phải gánh quá nhiều coroutine, kết nối và context-switching đồng thời nên xuất hiện hàng đợi nội bộ.

### 2.2 Tail latency

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 188.7 | 226.6 | 242.2 |
| 0.03 (mặc định) | 253.5 | 241.7 | 1702.7 |
| 0.1 | 393.5 | 1701.0 | 1718.9 |

**Nhận xét:** Chỉ số nào nhạy nhất với request chậm? Vì sao SLO không nên đặt theo average?

- **p99 và p95 nhạy nhất với tail latency:** khi `MOCK_SLOW_RATE` tăng từ `0 → 0.03` (chỉ 3% request chậm), `avg` chỉ tăng từ `188.7 ms` lên `253.5 ms` (+64.8 ms) và `p95` gần như giữ nguyên (`241.7 ms`), nhưng **`p99` nhảy vọt hơn 7 lần lên `1702.7 ms`**. Khi `MOCK_SLOW_RATE = 0.1` (> 5% request chậm), cả **`p95` cũng vọt lên `1701.0 ms`** trong khi `avg` mới là `393.5 ms` (vẫn dưới 500 ms).
- **Không đặt SLO theo average** vì số trung bình bị làm mượt bởi ~90–97% request nhanh, che giấu hoàn toàn trải nghiệm tệ hại của nhóm người dùng gặp request chậm. Đặt SLO theo `p95`/`p99` mới phản ánh đúng tail latency.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 56.8 | 109.0 | 113.7 |
| Tổng cost (USD) | $0.0004 | $0.00076 | $0.00079 |
| Cost / câu đúng (USD) | $0.00039975 | $0.00003619 | $0.00003436 |
| Quality gate | ❌ FAIL | ✅ PASS (ngưỡng ≥ 80%) | ✅ PASS (ngưỡng ≥ 100%, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` | `token`, `hết hạn`, `chữ ký` | Thêm entry `(["jwt"], ...)` vào `KNOWLEDGE_BASE` trong `utils/mock_llm.py` giải thích JWT có chữ ký số và thời điểm hết hạn so với API key |
| `scaling-03` | `cpu`, `memory`, `custom metrics` | Thêm entry `(["hpa", "kubernetes", "autoscal"], ...)` vào `KNOWLEDGE_BASE` mô tả Kubernetes HPA scale theo CPU, memory và custom metrics |

*(Đã đồng bộ 2 entry này sang cả `production/utils/mock_llm.py` và thêm workflow CI [.github/workflows/eval.yml](.github/workflows/eval.yml) chạy `python eval/run_eval.py --url http://localhost:8000 --min-accuracy 0.85` — khi không đạt accuracy hoặc có regression, script trả `exit code 1` để GitHub Actions chặn merge PR.)*

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

Agent `v2` có thêm bước retrieval nên tốn gần **gấp đôi token mỗi câu** (`56.8 → 113.7` tokens) và latency `p95` nhích tăng (`199.1 ms → 220.3–234.2 ms`), nhưng độ chính xác tăng vượt trội từ **4.3% lên 100%**. Nếu xét chỉ số **cost / câu đúng**, `v2` (`$0.00003436`) **rẻ hơn ~11.6 lần** so với `v1` (`$0.00039975`) vì `v1` trả lời sai 22/23 câu nên hầu hết chi phí bỏ ra là vô ích.

---

## 4. Observability stack (production)

### 4.1 Screenshot

- [x] [Dashboard Grafana khi đang có tải](screenshots/grafana-dashboard.png)
- [x] [Một trace chậm trong Jaeger](screenshots/jaeger-slow-trace.png)
- [x] [Một trace lỗi trong Jaeger](screenshots/jaeger-error-trace.png)
- [x] [Trang Alerts của Prometheus với các alert đang firing](screenshots/prometheus-alert-firing.png)

**Trả lời Exercise 7.4 (quan sát từ stack với 30 users Locust):**
1. **p95 và avg:** Trong phiên đo 30 users, Prometheus ghi nhận `avg ≈ 230.4 ms` và `p95 ≈ 293.6 ms` (trên dashboard Grafana tại thời điểm chụp: `avg/p95 = 293.67 ms`, `p99 ~ 1.7–1.8s`). Khoảng cách lớn giữa `avg`/`p95` với `p99` phản ánh 3% request rơi vào nhánh chậm bất thường của mock LLM.
2. **Requests/s theo instance:** Nginx chia traffic gần như đều 50/50 theo round-robin giữa 2 instance (`172.18.0.4:8000` đạt `5.55 req/s`, `172.18.0.7:8000` đạt `5.66 req/s`).
3. **Vì sao input tokens/s (`860.9 tok/s`) lớn hơn output tokens/s (`450.3 tok/s`):** Với RAG (v2), prompt đầu vào gồm `SYSTEM_PROMPT` + context tài liệu truy xuất từ `KNOWLEDGE_BASE` + câu hỏi nên dài hơn nhiều so với câu trả lời ngắn gọn ở đầu ra.
4. **`GET http://localhost:8080/metrics`:** Trả về **`HTTP 404`** vì `nginx.conf` chủ động chặn route `= /metrics` từ bên ngoài để tránh lộ dữ liệu nội bộ (RPS, route, trạng thái hệ thống); Prometheus scrape trực tiếp container agent qua mạng bridge nội bộ `obs_net`.

### 4.2 Thí nghiệm "phá hệ thống"

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` (`for: 1m`) | `95.2 s` (~1.6 phút) | `Error rate` & `Requests/s theo status code` |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` (`for: 2m`) | `145.2 s` (~2.4 phút) | `Latency p95` & `Latency /ask — p50 / p95 / p99` |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` (`for: 2m`) | `145.2 s` (~2.4 phút, rate `$11.18/giờ`) | `Cost burn rate (USD/giờ)` & `LLM latency p95 theo model` |
| D | `docker pause` 1 instance | `AgentInstanceDown` (`for: 30s`) | `45.1 s` | `Instances up` (tụt từ 2 xuống 1; lỗi 504 xảy ra ở Nginx không hiện trên metric của agent) |
| E | `AGENT_VERSION=v1` | Không có alert nào (`[]`) | — | `Retrieval hit ratio` biến mất, `Tokens/s` giảm mạnh, bảng `agent_info` chuyển `version="v1"` |

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Observability hạ tầng (CPU, HTTP status, latency) chỉ đo được **tính khả dụng và tốc độ**, không đo được **chất lượng ngữ nghĩa** của câu trả lời. Để phát hiện lỗi giảm chất lượng như nhầm sang `v1` trong production, cần kết hợp:
1. **Quality gate trong CI/CD:** chạy `eval/run_eval.py` trên golden dataset trước mỗi lần deploy, chặn release nếu accuracy tụt hoặc có regression.
2. **Giám sát metric chất lượng / pipeline trên traffic thật:** theo dõi `agent_retrieval_total` (hit/miss ratio), phân bố độ dài context/output, feedback người dùng (thumbs up/down), và **online LLM-as-a-judge sampling** đánh giá ngẫu nhiên một tỉ lệ request production.
3. **Alert cho thay đổi bất thường về phiên bản/pipeline:** ví dụ cảnh báo khi `agent_info{version="v1"}` xuất hiện hoặc tỉ lệ `retrieval miss` tăng đột biến.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất tìm được trong Jaeger:

- `trace_id`: `273c258d7cd084877efc9c5d57fe1f77`
- Tổng thời gian: `1716.6 ms` (log `http_request` ghi `1711.1 ms`)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (`1697.1 ms`, chiếm **98.9%** tổng thời gian trace; trong khi `agent.retrieve_context` chỉ mất `17.3 ms`, chiếm `1.0%`)
- Dòng log JSON tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T08:39:25.639384+00:00", "level": "INFO", "service": "observable-agent", "instance": "55bc3ac77996", "event": "llm_call", "trace_id": "273c258d7cd084877efc9c5d57fe1f77", "span_id": "f1ef481c6b0283c1", "request_id": "ecfeeea1a0fc", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 95, "output_tokens": 55, "cost_usd": 4.7e-05, "llm_ms": 1692.4}
```

*(Ngoài ra, trace lỗi tham chiếu trong ảnh `jaeger-error-trace.png` có `trace_id`: `1d5cbee4cfbcbdee9a2728eed5ce5b11`, tương ứng dòng log `llm_error`: `{"ts": "2026-11-26T08:39:20.556106+00:00", "level": "INFO", "service": "observable-agent", "instance": "55bc3ac77996", "event": "llm_error", "trace_id": "1d5cbee4cfbcbdee9a2728eed5ce5b11", "span_id": "47c15831e14c657b", "request_id": "72f1815ded4a", "error": "Upstream LLM error: 503 Service Unavailable (mock)"}`.)*

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu trích từ `benchmark-results/scale_1_stats.csv` và `benchmark-results/scale_3_stats.csv` (dòng **Aggregated** và riêng **`POST /ask`**):

| Số instance | RPS (Aggregated / `/ask`) | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 65.56 / 59.31 | 190 / 200 | 270 / 280 | 1700 / 1700 | 75 / 7783 (0.96%) — `/ask`: 1.07% |
| 3 | 65.90 / 59.82 | 190 / 190 | 240 / 250 | 1700 / 1700 | 77 / 7872 (0.98%) — `/ask`: 1.07% |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

- **RPS và p95 chỉ thay đổi rất nhẹ** (`65.56 → 65.90 req/s`, `p95` giảm nhẹ từ `270 → 240 ms` / `/ask` từ `280 → 250 ms`), còn `p99` giữ nguyên ở `1700 ms`.
- **Nguyên nhân & nút thắt:**
  1. Trong bài test Locust, mỗi user nghỉ `between(0.5, 2)` giây giữa các request (`locustfile.py`), nên 100 user chỉ tạo ra ~65 req/s — mức tải này **chưa làm bão hòa 1 instance** (ở Bước 1 một instance đã xử lý tới ~108 req/s), nên tăng lên 3 instance không tạo thêm throughput đáng kể.
  2. Nút thắt của **latency mỗi request** nằm ở **upstream LLM** (`mock-llm` mất ~120–180 ms và 3% request bị chậm +1500 ms). Việc scale ngang số container giúp tăng **tổng throughput khi tải cực lớn** và tăng **tính sẵn sàng (HA)** khi 1 instance chết, nhưng không làm giảm thời gian chờ của một lần gọi LLM đơn lẻ.

---

## 6. Kết luận

- 3 điều học được về benchmark & observability:
  1. Không đánh giá latency qua trung bình (`avg`) mà phải dùng `p95`/`p99` kết hợp load test đúng tải thực tế để nhìn ra tail latency.
  2. Cần chạy eval trên golden dataset kèm quality gate (`run_eval.py`) trong CI/CD vì hạ tầng (metrics/alerts) vẫn xanh hoàn toàn khi chất lượng câu trả lời bị giảm (như thí nghiệm `AGENT_VERSION=v1`).
  3. 3 trụ cột **Metrics – Traces – Logs** phải liên kết bằng `trace_id` / `request_id`: dashboard báo chậm → Jaeger chỉ ra đúng span `chat mock-llm` chiếm 98.9% → grep `trace_id` trong JSON log để thấy chi tiết token/model/lỗi.
- Nếu đưa agent này lên production thật, sẽ bổ sung thêm:
  1. Metric **Time-To-First-Token (TTFT)** và **tokens/s streaming** cho trải nghiệm chat realtime.
  2. **Retrieval quality / cache hit rate** và **rate-limit / budget-exceeded counter (`429`, `402`)** theo tenant.
  3. **Synthetic probe / blackbox exporter** từ bên ngoài Load Balancer để bắt các lỗi ở tầng proxy/Nginx (như 502/504) mà metric nội bộ của agent không nhìn thấy.

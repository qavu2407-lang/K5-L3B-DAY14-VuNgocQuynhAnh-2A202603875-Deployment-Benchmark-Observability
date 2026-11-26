# Benchmark & Observability Report — Day 14

**Họ tên:** Vũ Ngọc Quỳnh Anh — 2A202603875
**Ngày chạy:** 2026-11-26
**Môi trường:** MacBook Pro Intel Core i5-8257U 1.4 GHz (4 nhân / 8 luồng), 8 GB RAM, macOS; Python 3.12. Bước 1 chạy local, không Docker: agent và `load_test.py` chạy chung một máy.

Số liệu mục 2–3 lấy từ `reports/*.json` (bản gốc ở `06-lab-complete/benchmark-observability/develop/reports/`).

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Một request bình thường mất ~200 ms (LLM 120 ms + jitter + retrieval 20 ms), đo được p50 ≈ 197 ms. 500 ms cho dư ~2,5 lần, nên tải tăng nhẹ không vi phạm nhưng nghẽn thật thì bắt được. Đặt theo p95 vì 3% request chậm (~1,7 s) làm sai lệch số trung bình |
| Error rate `/ask` | ≤ 2 % | Mock LLM tự lỗi ~1% (`MOCK_ERROR_RATE=0.01`), nên phần lỗi được phép (error budget) 2% đủ chứa phần lỗi upstream này mà vẫn bắt được khi lỗi tăng gấp đôi. Alert đặt lỏng hơn (5% trong 1 phút) để tránh báo động vì spike ngắn |
| Accuracy trên golden dataset | ≥ 80 % và không có câu regression | Ngưỡng mặc định của quality gate `run_eval.py`. Điều kiện "không regression" chặn bản mới làm sai câu mà bản cũ đã đúng, kể cả khi tổng accuracy vẫn ≥ 80% |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

`--requests 300`, `MOCK_SLOW_RATE=0.03` (mặc định).

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.1 | 196.2 | 238.1 | 1685.7 | 1.00% | ✅ PASS |
| 10 | 34.89 | 197.2 | 288.7 | 1716.0 | 2.00% | ✅ PASS (error rate đúng bằng ngưỡng 2%) |
| 50 | 39.87 | 515.2 | 3618.1 | 4846.6 | 0.67% | ❌ FAIL (p95) |
| 100 | 33.54 | 1757.2 | 5881.6 | 6772.6 | 0.33% | ❌ FAIL (p95) |

**Nhận xét:** RPS chỉ tăng tuyến tính khi tải còn thấp, rồi chững lại và giảm.

- **Từ c=1 lên c=10:** RPS tăng ~8,5 lần (4.1 → 34.89), p50 gần như không đổi (196 → 197 ms). Đúng theo định luật Little: RPS ≈ concurrency / avg latency = 10 / 0,254 s ≈ 39. Hệ thống chưa bão hoà nên mỗi request vẫn được phục vụ ngay.
- **Từ c=10 lên c=50 và c=100:** RPS gần như đứng yên (~40) rồi giảm (33.54), còn p50 tăng 9 lần (197 → 1757 ms). Request phải xếp hàng chờ: thêm concurrency chỉ làm hàng đợi dài hơn chứ không tăng thông lượng.
- **Nút thắt nằm ở công cụ đo, không phải agent.** Mình đo CPU khi chạy c=100: process agent chỉ dùng ~4% CPU (mock LLM dùng `asyncio.sleep`, không tốn CPU), còn `load_test.py` (1 process Python, httpx async) dùng 60–90%. Client không xử lý kịp response, nên p50/p95 ở c=50–100 có cả thời gian chờ phía client. Ở mục 2.2, cùng agent đó vẫn đạt 96 RPS với c=20 khi tắt request chậm, chứng tỏ agent chưa phải giới hạn.
- **Bài học:** trước khi kết luận về server, phải kiểm tra máy tạo tải không bị nghẽn (theo dõi CPU của client, hoặc chạy công cụ tải ở máy khác / dùng nhiều worker như Locust distributed, k6).
- Error rate giảm khi concurrency tăng chỉ là ngẫu nhiên. Lỗi đến từ mock LLM (~1%, mỗi lượt 300 request chỉ có 1–6 lỗi), không phụ thuộc tải.

### 2.2 Tail latency

v2 khởi động lại với từng giá trị `MOCK_SLOW_RATE`, chạy `--requests 300 --concurrency 20`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 202.8 | 236.2 | 269.8 |
| 0.03 (mặc định) | 269.1 | 268.1 | 1712.7 |
| 0.1 | 312.7 | 1683.8 | 1712.7 |

**Nhận xét:** Chỉ số nhạy nhất là percentile ở đuôi, đúng tại mức percentile mà tỉ lệ request chậm vượt qua.

- **Tỉ lệ chậm từ 0 lên 3%:** p99 tăng 6,3 lần (270 → 1713 ms) vì 3% request chậm đã vượt mốc 1%. p95 chỉ tăng nhẹ (236 → 268 ms) vì 3% vẫn nằm dưới mốc 5%.
- **Tỉ lệ chậm từ 3% lên 10%:** đến lượt p95 nhảy 6,3 lần (268 → 1684 ms).
- **avg chỉ tăng 54%** (203 → 313 ms) dù 10% người dùng phải chờ ~1,7 s.
- **p50 gần như không đổi** (201.9 / 198.9 / 198.1 ms). Nhìn p50 hay avg sẽ không thấy sự cố.
- **Vì sao không đặt SLO theo average:** avg trộn nhiều request nhanh với vài request rất chậm nên che mất trải nghiệm xấu. Ở mức 10% chậm, avg 313 ms vẫn "đạt" ngưỡng 500 ms, trong khi cứ 10 người thì 1 người chờ gần 2 giây. p95/p99 trả lời đúng câu hỏi "người dùng tệ nhất (5% / 1%) phải chờ bao lâu".
- Request chậm còn kéo RPS xuống (96 → 60 → 51 req/s) vì chúng chiếm chỗ của những request khác suốt 1,7 s.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100% (23/23) |
| Avg tokens / câu | 56.3 | 108.8 | 116.3 |
| Tổng cost (USD) | 0.000394 | 0.000758 | 0.000813 |
| Cost / câu đúng (USD) | 0.00039375 | 0.00003607 | 0.00003534 |
| Quality gate | FAIL (accuracy < 80%) | PASS (≥ 80%, 0 regression so với v1) | PASS (≥ 100%, 0 regression so với v2) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| `security-02` ("JWT khác gì API key trong xác thực?") | `token`, `hết hạn`, `chữ ký` (score 0.00) | Không có tài liệu nào trong `KNOWLEDGE_BASE` khớp câu hỏi, nên v2 trả câu chung chung. Thêm entry kích hoạt bởi `jwt`, `api key`, `xác thực`: JWT là token có thời điểm hết hạn, server kiểm tra chữ ký thay vì tra database |
| `scaling-03` ("Kubernetes HPA scale dựa trên những chỉ số nào?") | `cpu`, `memory`, `custom metrics` (score 0.00) | Cũng không khớp tài liệu nào. Thêm entry kích hoạt bởi `kubernetes`, `hpa`, `autoscal`: HPA scale theo CPU, memory hoặc custom metrics |

Trước khi thêm, đã kiểm tra các từ khoá kích hoạt mới chỉ xuất hiện trong đúng 2 câu này của golden dataset, để không đổi tài liệu được chọn cho câu khác. Eval cuối chạy với `--baseline reports/eval_v2.json`: 2 câu được cải thiện, 0 regression.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:**

- **Chất lượng:** v2 thêm bước retrieval (RAG) nên accuracy tăng từ 4.3% lên 91.3%.
- **Chi phí:** prompt có thêm context nên token/câu tăng gấp ~1,9 lần (56.3 → 108.8) và tổng cost tăng gấp ~1,9 lần.
- **Latency:** p95 trong eval tăng 191.9 → 247.1 ms (+55 ms, do retrieval ~20 ms và câu trả lời dài hơn).
- **Tính trên mỗi câu trả lời đúng thì v2 rẻ hơn ~10,9 lần** ($0.00039375 → $0.00003607). Cost/câu chỉ cho biết tốn bao nhiêu, còn cost/câu đúng cho biết tốn bao nhiêu cho một kết quả có ích. Câu trả lời sai vừa tốn tiền vừa không có giá trị, nên đây mới là chỉ số dùng để so sánh hai phiên bản.
- **Sau khi sửa KB:** token/câu tăng nhẹ (+7.5) vì 2 câu giờ có context. Cost/câu đúng vẫn giảm tiếp, vì số câu đúng tăng nhanh hơn chi phí.

**Quality gate trong CI (Exercise 7.3):** `run_eval.py` trả exit code 1 khi accuracy dưới ngưỡng hoặc có regression. Chạy v1 với `--baseline reports/eval_v2.json` ra **exit code 1**, nên có thể dùng làm bước chặn merge:

```yaml
# .github/workflows/eval.yml (trích bước chính)
- name: Quality gate
  working-directory: 06-lab-complete/benchmark-observability/develop
  run: |
    AGENT_VERSION=v2 PORT=8002 python app.py &
    sleep 3
    python eval/run_eval.py --url http://localhost:8002 \
      --baseline reports/eval_v2_fixed.json --min-accuracy 0.8
```

Bước nào trả exit code ≠ 0 thì job đỏ. Đặt job này là *required status check* trong branch protection của `main`, thì PR làm accuracy tụt hoặc làm sai câu đang đúng sẽ không merge được.

---

## 4. Observability stack (production)

Stack chạy bằng `docker compose -p k5-day14-observability ...`. Unit test alert (`promtool test rules`): `SUCCESS`.

**2 lỗi trong code mẫu, đã sửa trước khi đo:**
- `production/Dockerfile`: user `agent` có home là `/app` nhưng package được chép vào `/home/agent/.local`, nên Python không tìm thấy `uvicorn` và agent crash liên tục (nginx trả 502). Sửa `useradd -d /home/agent`.
- Lệnh `docker compose run locust ...` tự bật lại service phụ thuộc theo `deploy.replicas: 2`, làm `--scale agent=1` bị đè thành 2 instance. Lần đo "1 instance" đầu tiên vì vậy bị sai (25,9% lỗi, phần lớn là 502 "no live upstreams" khi instance mới đang khởi động). Đã đo lại với `docker compose run --rm --no-deps locust ...`.

### Exercise 7.4: Trả lời câu hỏi

Số lấy đúng lúc chụp `screenshots/grafana-dashboard.png` (23:44:38 ngày 2026-11-26): stack mặc định (2 instance agent, `MOCK_SLOW_RATE=0.03`), Locust headless 30 user, ramp 5. Giá trị đọc bằng đúng các query PromQL của dashboard (cửa sổ `rate[1m]`) qua API của Prometheus tại thời điểm đó; Traffic 18.3 req/s và p95 433.57 ms trùng với ảnh. Ô Error rate trong ảnh bị tooltip che, giá trị lúc đó là 1.79%.

1. **p95 và avg:** p95 = **434 ms**, avg = **248 ms**, p50 = 191 ms, error rate 1.79%. p95 lớn gấp ~1,75 lần avg, avg lớn hơn p50 ~30%: phân bố latency có đuôi dài. Phần lớn request xong trong ~200 ms, nhưng 3% request chậm của mock LLM (~1,7 s) kéo avg lên và nằm ở đuôi. avg chỉ cho biết "trung bình ổn", không cho biết nhóm người dùng chậm phải chờ bao lâu; p95/p99 mới cho biết.
   Lần đo trước đó (23:27, cùng tải, nhưng máy đang chạy thêm một stack Docker khác giành CPU) cho p95 1283 ms, avg 496 ms: mỗi agent chạm trần `cpus: 0.5`, request phải xếp hàng, đuôi dài thêm hẳn. Khi đó avg vẫn dưới SLO 500 ms trong khi p95 đã vượt gấp 2,5 lần, đúng ví dụ về việc avg che giấu sự cố.
2. **Nginx có chia đều cho 2 instance không:** có. `172.23.0.2` nhận 9.04 req/s, `172.23.0.3` nhận 9.26 req/s (49% / 51%), panel "Requests/s theo instance" thấy 2 đường gần trùng nhau. Upstream không khai báo thuật toán nên Nginx dùng round-robin mặc định, chia theo lượt. Chênh lệch nhỏ là do metric được đếm khi request *kết thúc* trong cửa sổ 1 phút.
3. **Vì sao input tokens/s lớn hơn output tokens/s:** input **1326 tokens/s**, output **705 tokens/s** (gấp ~1,9 lần). Agent v2 làm RAG: prompt gửi LLM gồm câu hỏi **cộng với context lấy được từ retrieval**, còn câu trả lời thì ngắn. Ví dụ một dòng log: `input_tokens: 83`, `output_tokens: 44`. Lưu ý panel Tokens/s là biểu đồ xếp chồng (`stacking: normal`): đường trên cùng là tổng input + output, không phải output, nên nhìn nhanh dễ đọc nhầm là output lớn hơn.
4. **`curl http://localhost:8080/metrics`:** trả `HTTP/1.1 404 Not Found` (trang 404 của Nginx). `nginx.conf` có `location = /metrics { return 404; }`: `/metrics` không được mở ra ngoài, vì nó lộ route, lưu lượng, chi phí và thông tin hệ thống. Prometheus vẫn scrape được vì nó gọi thẳng `agent:8000/metrics` trong mạng Docker nội bộ, không đi qua Nginx.

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải: `screenshots/grafana-dashboard.png`
- [x] Một trace chậm trong Jaeger: `screenshots/jaeger-slow-trace.png`
- [x] Một trace lỗi trong Jaeger (có event `exception`): `screenshots/jaeger-error-trace.png`
- [x] Trang Alerts của Prometheus có alert đang **firing**: `screenshots/prometheus-alert-firing.png` (3 alert cùng firing: `AgentHighErrorRate`, `AgentHighLatencyP95`, `LLMCostBurnRateHigh`)

### 4.2 Thí nghiệm "phá hệ thống"

A và B chạy **cùng lúc** (một file `.env` có cả 2 biến), 3 instance agent, Locust 30 user. Mốc thời gian tính từ lúc `docker compose up -d` áp dụng `.env` (17:29:53); trạng thái alert lấy từ `/api/v1/alerts`, kiểm tra mỗi 5 giây.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | `AgentHighErrorRate` | pending sau 47 s, **firing sau 104 s** (`for: 1m`) | Error rate; Requests/s theo status code (đường 503) |
| B | `MOCK_SLOW_RATE=0.3` | `AgentHighLatencyP95` | pending sau 47 s, **firing sau 166 s** (`for: 2m`) | Latency p95 (đỏ, 1.88 s); Latency /ask p50/p95/p99: p95/p99 vọt lên 4–5 s, p50 gần như không đổi |
| C | `LLM_MODEL=mock-llm-large` | `LLMCostBurnRateHigh` | pending sau 71 s, **firing sau 192 s** (`for: 2m`) | Cost burn rate: $0.33/giờ → $11.08/giờ (rate 1 phút, ~33 lần); LLM latency p95 tăng |
| D | `docker pause` 1 instance | `AgentInstanceDown` | pending sau 10 s, **firing sau 40 s** (`for: 30s`) | Instances up 3 → 2 (`up{instance="172.23.0.7:8000"} = 0`). Panel Error rate vẫn xanh (0.63%) |
| E | `AGENT_VERSION=v1` | **Không có** | — | Retrieval hit ratio mất hẳn; tokens/s giảm một nửa; bảng version đổi sang `v1` |

**C, D, E chạy ở một lượt riêng** (17:47–17:58): stack mới, 3 agent, Locust 10 user (`--csv /mnt/results/chaos`). Tải nhẹ hơn A/B để chi phí nền chỉ $0.33/giờ, dưới ngưỡng $2/giờ; nếu chi phí nền đã vượt ngưỡng thì thí nghiệm C không chứng minh được gì. Mỗi thí nghiệm đổi `.env`, áp dụng bằng `docker compose up -d --no-deps --scale agent=3 agent`, rồi trả về mặc định trước khi chạy thí nghiệm sau. D dùng `docker pause` / `docker unpause` (17:56:52 → 17:58:03).

- **C:** chi phí trên mỗi request tăng mạnh (model large đắt hơn ~16 lần cho mỗi token và trả lời dài hơn). Alert dùng `rate(...[5m])` nên mất thêm thời gian để cửa sổ 5 phút đầy chi phí mới, rồi thêm 2 phút `for`. Sau khi trả về model nhỏ, alert vẫn firing thêm vài phút (lúc 17:55 còn $5.21/giờ) vì cửa sổ 5 phút vẫn chứa chi phí cũ.
- **D:** `AgentInstanceDown` là alert nhanh nhất (30 s `for` + 1 lần scrape). Trong ~70 s pause, Locust ghi thêm **11 lỗi 504** (`chaos_failures.csv`: 7 → 18), nhưng error rate trên metric của agent chỉ 0.63%. Lý do: 504 sinh ra ở Nginx khi chờ instance bị treo quá `proxy_read_timeout`. Request đó chưa bao giờ được agent xử lý xong, nên `http_requests_total` của agent không đếm nó. Metric chỉ phản ánh những gì chính service đó thấy, nên cần giám sát thêm ở tầng load balancer hoặc synthetic check từ bên ngoài. (`docker pause` chứ không `docker stop`: container bị stop biến mất khỏi DNS, Prometheus coi target không còn tồn tại chứ không phải "down", nên không có alert.) Các lỗi 502 trong `chaos_failures.csv` (276 `/ask`, 27 `/health`) xảy ra lúc các container agent được tạo lại để nhận `.env` ở C/E, không phải do D.
- **E:** so sánh cùng tải ~6 RPS. Lúc 17:49:20 (v2): retrieval hit 5.51/s + miss 0.60/s, 684.8 tokens/s (~113 token/req), p95 349 ms. Lúc 17:55:44 (v1): không còn retrieval, 342.6 tokens/s (~56 token/req), p95 198 ms, error rate 0.3%. **Mọi chỉ số hạ tầng đều tốt lên** trong khi accuracy thật tụt từ 100% xuống 4.3% (mục 3). Không có alert mới; `LLMCostBurnRateHigh` lúc đó vẫn firing là phần còn lại từ C.

- **`LLMCostBurnRateHigh` đã firing từ trước khi đổi cấu hình**, do 2 lượt benchmark 100 user (mục 5) đẩy cost burn rate lên trên $2/giờ (panel Cost burn rate vượt đường đỏ). Ngưỡng $2/giờ được đặt cho tải thường, nên tải benchmark cũng đủ kích hoạt.
- Lúc container được tạo lại để nhận `.env`, `AgentInstanceDown` chuyển sang pending vài giây rồi về inactive, vì chưa kéo dài đủ `for: 30s`. Đây đúng là vai trò của `for`: không báo động khi restart theo kế hoạch.
- Thời gian tới lúc firing ≈ thời gian để `rate(...[1m])` phản ánh lỗi mới + thời gian `for` + chu kỳ scrape/đánh giá (~15 s). Vì vậy alert latency (`for: 2m`) đến sau alert lỗi (`for: 1m`) khoảng 1 phút.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Lỗi chất lượng không làm metric hạ tầng (latency, error rate, up) thay đổi theo hướng xấu: v1 còn nhanh hơn và rẻ hơn. Cần đo chính chất lượng:
- Chạy eval golden dataset (`run_eval.py`) trong CI trước mỗi lần deploy, và chặn merge bằng exit code (mục 3).
- Trong production, chạy eval định kỳ (synthetic check) với bản đang chạy và đẩy accuracy thành metric để đặt alert.
- Theo dõi metric gián tiếp như retrieval hit ratio và tokens/câu: v1 không có retrieval nên hit ratio về 0.
- Gắn nhãn `version` trên `agent_info` để thấy ngay bản nào đang phục vụ, và thu thập phản hồi người dùng (👍/👎).

### 4.3 Debug bằng trace

Trace chậm nhất (tìm trong log agent lúc đang bật `MOCK_SLOW_RATE=0.3`, rồi mở bằng trace ID trong Jaeger):

- `trace_id`: `6ae1e3b444333c7600c2157ec848f1b0`
- Tổng thời gian: 2069.1 ms (Jaeger: 2.1 s, 4 span)
- Span chiếm nhiều thời gian nhất: `chat mock-llm-small` (1652.4 ms, ~80%). `agent.retrieve_context` chỉ 16.2 ms. Request chậm do upstream LLM, không phải do code của agent.
- Dòng log tương ứng (grep theo `trace_id`):

```json
{"ts": "2026-11-26T10:33:24.514859+00:00", "level": "INFO", "service": "observable-agent", "instance": "7943b880f492", "event": "llm_call", "trace_id": "6ae1e3b444333c7600c2157ec848f1b0", "span_id": "3b6a32d7098da54a", "request_id": "eab243edb231", "model": "mock-llm-small", "agent_version": "v2", "input_tokens": 83, "output_tokens": 44, "cost_usd": 3.9e-05, "llm_ms": 1652.4}
{"ts": "2026-11-26T10:33:24.516222+00:00", "level": "INFO", "service": "observable-agent", "instance": "7943b880f492", "event": "http_request", "trace_id": "6ae1e3b444333c7600c2157ec848f1b0", "span_id": "3b6a32d7098da54a", "request_id": "eab243edb231", "method": "POST", "route": "/ask", "status": 200, "ms": 2069.1}
```

Trace lỗi (`screenshots/jaeger-error-trace.png`): `trace_id` `7f875766bee1fa86eb776843d87c3f92`, `/ask` trả 503 sau 869 ms. Span `chat mock-llm-small` có `error.type = upstream_unavailable` và event `exception`: `Upstream LLM error: 503 Service Unavailable (mock)`. Log tương ứng là `"event": "llm_error"` có cùng `trace_id`.

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

Số liệu dòng `/ask` trong `benchmark-results/scale_1_stats.csv` và `scale_3_stats.csv`. Chạy bằng `docker compose run --rm --no-deps locust ... -u 100 -r 10 -t 2m`; trước khi chạy đã kiểm tra số instance và target Prometheus.

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 53.94 | 220 | 1200 | 2000 | 71 / 6355 (1.12%) |
| 3 | 57.46 | 210 | 730 | 1700 | 77 / 6791 (1.13%) |

**Giải thích kết quả:** Scale lên 3 instance **cải thiện p95** (1200 → 730 ms, −39%) nhưng **gần như không tăng RPS** (+6,5%) và không đổi p50.

- **RPS không tăng vì tải là vòng kín.** Mỗi user Locust nghỉ 0,5–2 s (trung bình 1,25 s) giữa 2 request, nên 100 user chỉ tạo tối đa khoảng 100 / (1,25 s + latency) ≈ 60 RPS. Server có thêm sức chứa thì số request đến vẫn vậy.
- **p95 giảm vì mỗi instance chia tải ít hơn.** Mỗi agent bị giới hạn `cpus: 0.5`. Với 1 instance, ~54 RPS đủ làm request xếp hàng chờ CPU. Chia cho 3 instance thì hàng đợi ngắn lại.
- **p50 (~210 ms) và p99 không giảm theo số instance**, vì chúng do mock LLM quyết định: độ trễ nền 120 ms + jitter + retrieval, và 3% request chậm thêm ~1,5 s (p99 ≈ 1,7–2 s). Đây là nút thắt chính: **thời gian chờ LLM upstream**. Thêm instance agent không làm LLM trả lời nhanh hơn. Panel "LLM latency p95 theo model" giữ nguyên dù số instance thay đổi.
- Failures ~1,1% ở cả 2 lần đều là 503 do mock LLM (`MOCK_ERROR_RATE=0.01`), không phải do quá tải.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Phải nhìn percentile chứ không nhìn trung bình**, và phải đúng percentile. 3% request chậm làm p99 tăng 6 lần nhưng p95 gần như không đổi; lên 10% thì đến lượt p95. avg và p50 che giấu cả hai trường hợp.
  2. **Phải kiểm tra công cụ đo trước khi kết luận về hệ thống.** `load_test.py` nghẽn CPU trước agent (agent ~4% CPU). `docker compose run` lặng lẽ thêm instance làm sai benchmark scale. Locust vòng kín giới hạn RPS bằng số user chứ không bằng sức chứa server. Không kiểm tra thì cả 3 lần đều dễ kết luận sai.
  3. **Hạ tầng xanh không có nghĩa là câu trả lời đúng.** Metrics, traces và logs cho biết nhanh hay chậm, lỗi ở đâu (log → `trace_id` → span LLM chiếm 80% thời gian). Nhưng chỉ eval trên golden dataset mới bắt được agent trả lời sai, nên eval phải là một bước chặn trong CI.
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - **Accuracy từ eval định kỳ** trên bản đang chạy, alert khi giảm so với baseline. Thêm retrieval hit ratio và tỉ lệ phản hồi 👎 của người dùng.
  - **Alert theo SLO burn rate** (nhiều cửa sổ 5 phút / 1 giờ) thay cho ngưỡng cố định, để giảm báo động giả.
  - **Giám sát tầng load balancer và synthetic check từ bên ngoài**, để bắt lỗi 502/504 mà agent không tự đếm được (như sự cố `no live upstreams` ở trên).
  - **Saturation theo instance:** CPU so với limit, độ dài hàng đợi request. Thêm alert ngân sách cost theo ngày bên cạnh burn rate theo giờ.

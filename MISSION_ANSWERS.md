# Day 14 Lab — Mission Answers

## Part 1: Localhost vs Production

### Exercise 1.1: Anti-patterns trong `01-localhost-vs-production/develop/app.py`

1. **Hardcode secret** (dòng 17–18): `OPENAI_API_KEY` và `DATABASE_URL` có mật khẩu nằm thẳng trong code → push lên GitHub là lộ, và còn nằm mãi trong lịch sử git.
2. **Không quản lý config** (dòng 21–22): `DEBUG = True`, `MAX_TOKENS = 500` cố định → muốn đổi giữa dev/prod phải sửa code và deploy lại.
3. **Dùng `print()` thay vì logging** (dòng 33, 38): không có level, không có cấu trúc → khó lọc, khó tìm trong hệ thống gom log.
4. **In secret ra log** (dòng 34): `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")`. Khi chạy thật, log hiện ra:
   `[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this`
   Ai đọc được log là lấy được key. Dòng 33 còn ghi nguyên câu hỏi của user (có thể chứa dữ liệu cá nhân).
5. **Không có health check**: gọi `GET /health` trả `404 Not Found` → platform không biết app còn sống hay đã treo để restart.
6. **Bind `localhost`** (dòng 51): chạy trong container thì bên ngoài không gọi vào được.
7. **Port cứng 8000** (dòng 52): Railway/Render cấp port qua biến `PORT` → app không đọc thì không nhận được traffic.
8. **`reload=True`** (dòng 53): chế độ dev, tốn tài nguyên và không ổn định trong production.
9. **Không có graceful shutdown**: không xử lý SIGTERM → deploy lại là cắt ngang request đang chạy.

### Exercise 1.2: Chạy bản develop

```
$ curl -X POST "http://localhost:8000/ask?question=Hello"
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}

$ curl -i http://localhost:8000/health
HTTP/1.1 404 Not Found
{"detail":"Not Found"}
```

Log server:

```
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.
```

Chạy bản production để so sánh:

```
$ curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
{"question":"Hello","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","model":"gpt-4o-mini"}

$ curl -i http://localhost:8000/health
HTTP/1.1 200 OK
{"status":"ok","uptime_seconds":21.1,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:50:52.530127+00:00"}

$ curl -i http://localhost:8000/ready
HTTP/1.1 200 OK
{"ready":true}
```

Log server production: `Uvicorn running on http://0.0.0.0:8000`, không có dòng nào in ra key.

### Exercise 1.3: Bảng so sánh

| Feature | Develop | Production | Vì sao quan trọng? |
|---|---|---|---|
| Config | Hardcode trong `app.py` | Đọc từ biến môi trường qua `config.py` | Cùng một code chạy được dev/staging/prod, chỉ đổi env. Không phải sửa code để đổi cấu hình |
| Secrets | Key nằm trong code | Đọc từ env; `validate()` báo lỗi ngay nếu thiếu `AGENT_API_KEY` khi `ENVIRONMENT=production` | Secret không vào git. Thiếu config thì app dừng ngay lúc khởi động thay vì lỗi ngầm lúc có user |
| Logging | `print()`, in cả secret | Log JSON, chỉ ghi `question_length`, không ghi nội dung hay key | JSON dễ lọc/tìm trong Datadog, Loki. Không lộ secret hay dữ liệu cá nhân |
| Health check | Không có (`/health` → 404) | `/health` → 200 kèm uptime, version | Platform gọi định kỳ, không trả 200 thì tự restart container |
| Readiness | Không có | `/ready` → 200, trả 503 khi chưa sẵn sàng | Load balancer chỉ gửi traffic vào instance đã sẵn sàng (đang khởi động hoặc đang tắt thì không gửi) |
| Shutdown | Tắt đột ngột | `lifespan` + bắt SIGTERM | Request đang xử lý được làm xong rồi mới tắt → deploy không làm user gặp lỗi |
| Host | `localhost` | `0.0.0.0` | Nhận kết nối từ ngoài container |
| Port | Cứng 8000 | Đọc `PORT` từ env | Cloud tự cấp port, app phải đọc theo |
| Input | Query string, không kiểm tra | Body JSON, thiếu `question` → 422 | Báo lỗi rõ ràng thay vì xử lý dữ liệu rỗng |

**Quan sát thêm:** khi chạy bản production, log không hiện dòng JSON nào ở mức INFO. Nguyên nhân: `config.py` gọi `logging.warning(...)` (`OPENAI_API_KEY not set`) lúc import, trước khi `app.py` gọi `logging.basicConfig(...)`. Lần gọi log đầu tiên đã tự cài cấu hình mặc định (mức WARNING, định dạng thường), nên `basicConfig` sau đó bị bỏ qua. Bài học: phải cấu hình logging **trước** mọi lệnh ghi log. Điều này áp dụng cho Part 6, nơi mỗi dòng log phải là JSON hợp lệ.

## Part 2: Docker

### Exercise 2.1: Dockerfile questions (`02-docker/develop/Dockerfile`)

1. **Base image:** `python:3.11` (dòng 8), bản Python đầy đủ (OS + Python runtime + build tools).
2. **Working directory:** `/app` (dòng 11), thư mục chứa code trong container.
3. **Vì sao COPY requirements.txt trước code:** Docker cache theo từng layer. Dependencies ít đổi, code đổi thường xuyên. Copy requirements trước thì khi chỉ sửa code, layer `pip install` vẫn dùng cache → build nhanh hơn nhiều.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, có thể ghi đè khi `docker run <image> <lệnh khác>`. `ENTRYPOINT` cố định, tham số khi `docker run` được nối vào sau.

### Exercise 2.2: Build & run develop container

```
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
$ docker run -d -p 8000:8000 --name agent-dev my-agent:develop
$ curl http://localhost:8000/health
{"status":"ok","uptime_seconds":104.0,"container":true}
$ curl -X POST "http://localhost:8000/ask?question=Hello"
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

Lần curl đầu tiên ngay sau `docker run -d` bị `Connection reset by peer`, vì container đã bật nhưng uvicorn chưa sẵn sàng. Đây là lý do cần readiness check.

### Exercise 2.3: Image size comparison (đo bằng `docker images my-agent`)

| Image | Disk usage | Content size (nén) |
|---|---|---|
| `my-agent:develop` (`python:3.11`, single-stage) | 1.67 GB | 426 MB |
| `my-agent:advanced` (`python:3.11-slim`, multi-stage) | 240 MB | 57.4 MB |
| **Giảm** | **≈ 85.6 %** | **≈ 86.5 %** |

Nhỏ hơn vì: (1) base `slim` thay cho bản full; (2) multi-stage: `gcc`, `libpq-dev` chỉ có ở stage `builder`, stage `runtime` chỉ copy `/root/.local` (packages đã cài); (3) `pip --no-cache-dir`.
Lợi ích: pull/deploy/scale nhanh hơn, ít package thừa → ít lỗ hổng bảo mật. Bản production còn chạy bằng user non-root và có `HEALTHCHECK`.

### Exercise 2.4: Docker Compose stack

```
Client ──► Nginx (:80, public) ──► Agent (:8000) ──► Redis (:6379)
                                          └────────► Qdrant (:6333)
         (agent, redis, qdrant chỉ nằm trong network "internal")
```

```
$ docker compose -p k5-day14-docker ps
k5-day14-docker-agent-1    Up (healthy)   8000/tcp
k5-day14-docker-nginx-1    Up             0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp
k5-day14-docker-qdrant-1   Up (healthy)   6333-6334/tcp
k5-day14-docker-redis-1    Up (healthy)   6379/tcp

$ curl http://localhost/health
{"status":"ok","uptime_seconds":62.6,"version":"2.0.0","timestamp":"2026-11-26T08:20:00.631302"}
$ curl -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Chỉ Nginx publish port ra host; agent/redis/qdrant không truy cập trực tiếp được từ ngoài. Agent dùng `depends_on: condition: service_healthy` nên chỉ khởi động sau khi Redis và Qdrant healthy.

## Part 3: Cloud Deployment

Theo CP6 của lớp K5: deploy luôn agent Part 6 (`06-lab-complete/`), không deploy app mẫu `03-cloud-deployment/`.

### Exercise 3.1: Deploy Railway (nền tảng chính)

**URL:** https://agent-production-cd50a0bd.up.railway.app (chi tiết trong `DEPLOYMENT.md`)

```
$ cd 06-lab-complete
$ railway init                      # project vinuni-day14lab-agent
$ railway add --database redis      # service Redis-rzY-
$ railway variables --set 'AGENT_API_KEY=<đã che>' --set ENVIRONMENT=production ...
$ railway variables --set 'REDIS_URL=${{Redis-rzY-.REDIS_URL}}' --service agent
$ railway up --service agent
```

4 lệnh tự kiểm CP6:

```
$ curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"
200
$ curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"
200
$ curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'
401
$ curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'
200
```

**Sự cố khi deploy và cách sửa** (agent không kết nối được Redis):

| # | Triệu chứng | Nguyên nhân | Cách sửa |
|---|---|---|---|
| 1 | `/health` và `/ready` đều 502. Log: `ValueError: Redis URL must specify one of the following schemes` | `REDIS_URL` trên Railway bị rỗng: zsh tự thay `${{Redis.REDIS_URL}}` thành rỗng vì không đặt trong nháy đơn. `os.getenv("REDIS_URL", default)` chỉ dùng default khi biến *không tồn tại*; biến rỗng thì trả `""` → `redis.from_url("")` lỗi ngay lúc import → cả app chết, kể cả `/health` | Đặt lại biến trong **nháy đơn**. Sửa `config.py`: `os.getenv("REDIS_URL") or "redis://localhost:6379/0"`, để URL rỗng không còn làm app crash (`/health` vẫn 200, `/ready` 503 đúng contract) |
| 2 | `/health` 200 nhưng `/ready` 503, `/ask` 503 (`redis_error: TimeoutError`). DNS `redis.railway.internal` phân giải được nhưng TCP timeout cả IPv4 lẫn IPv6 | Service Redis bị ghi đè bằng code agent: build log của Redis là các bước `pip install`, `COPY app/` của Dockerfile agent, log chạy báo `exec: docker-entrypoint.sh: not found`. Nguyên nhân là đã chạy `railway up` khi CLI đang link vào service Redis. Dashboard vẫn báo "Online / SUCCESS" vì bước build thành công | Xoá service Redis hỏng, tạo lại bằng `railway add --database redis`, trỏ `REDIS_URL` sang service mới. Từ đó luôn deploy bằng `railway up --service agent` |

Bài học: "Online" trên dashboard chỉ có nghĩa là build thành công. Phải xem log runtime và kiểm tra bằng `/ready`, vì `/health` cố ý không phụ thuộc Redis nên không phát hiện được lỗi này.

### Exercise 3.2: So sánh `railway.toml` và `render.yaml`

Chọn phần so sánh thay vì deploy thêm Render.

| | `railway.toml` | `render.yaml` |
|---|---|---|
| Phạm vi | Chỉ cấu hình build + deploy của **một** service | Blueprint mô tả **cả stack**: web service + Redis (`type: keyvalue`) |
| Redis & biến môi trường | Không khai báo trong file; tạo Redis và đặt biến bằng CLI/dashboard (`${{Redis-rzY-.REDIS_URL}}`) | Khai báo trong file: `REDIS_URL` lấy bằng `fromService` (`connectionString`), Render tự nối |
| Secret | Không nằm trong file; đặt bằng `railway variables` | `AGENT_API_KEY` dùng `sync: false`: có tên trong file nhưng giá trị nhập tay trên dashboard |
| Mã nguồn | `railway up` upload thư mục hiện tại (`06-lab-complete/`) nên `dockerfilePath = "Dockerfile"` | Render clone repo từ GitHub nên cần `rootDir: 06-lab-complete` |
| Health check | `healthcheckPath = "/health"`: chỉ dùng để quyết định bản deploy mới có được nhận traffic không | `healthCheckPath: /health`: dùng cho zero-downtime deploy và kiểm tra liên tục khi chạy |
| Restart | Khai báo rõ `restartPolicyType = "ON_FAILURE"`, tối đa 3 lần | Render tự restart, không cần khai báo |
| Region / plan | Chọn trên dashboard (`sfo`) | Ghi trong file (`region: singapore`, `plan: free`) |

Vì sao khác: Railway coi file config như phần bổ sung, còn hạ tầng thì tạo qua CLI/dashboard. Cách này nhanh nhưng dễ thao tác nhầm, như sự cố #2 ở trên. Render coi `render.yaml` là Infrastructure as Code: cả stack (agent + Redis + nối biến) nằm trong git, review và tạo lại được.

### Exercise 3.3: Pipeline Cloud Run (`03-cloud-deployment/production-cloud-run/`)

Mỗi lần push, `cloudbuild.yaml` chạy 4 bước nối tiếp nhau, bước sau chỉ chạy khi bước trước thành công (`waitFor`):
1. **test**: `pytest` trong `python:3.11-slim`. Test fail thì dừng pipeline, không build.
2. **build**: build Docker image, gắn 2 tag `$COMMIT_SHA` và `latest`, dùng `--cache-from latest` để tận dụng layer cache.
3. **push**: đẩy image lên Container Registry (`gcr.io`).
4. **deploy**: `gcloud run deploy` bằng tag `$COMMIT_SHA` (biết chính xác commit nào đang chạy, rollback được), lấy `OPENAI_API_KEY` từ Secret Manager.

`service.yaml` mô tả service lúc chạy: tự scale 1–10 instance (`minScale: 1` để tránh cold start), mỗi instance nhận tối đa 80 request cùng lúc, `livenessProbe` gọi `/health`, `startupProbe` gọi `/ready`, secret lấy qua `secretKeyRef`.

## Part 4: API Security

### Exercise 4.1: API Key authentication (`04-api-gateway/develop`, chạy với `AGENT_API_KEY=secret-key-123`)

```
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

- Key đọc từ env `AGENT_API_KEY`, không hardcode. Header `X-API-Key` được FastAPI `APIKeyHeader` đọc và kiểm tra trong dependency `verify_api_key`.
- Bản này tách **thiếu key → 401** và **sai key → 403** (`develop/app.py` dòng 43–51). Contract của Part 6 yêu cầu cả hai trường hợp đều trả 401.

### Exercise 4.2: JWT authentication (`04-api-gateway/production`)

Lấy token bằng `POST /auth/token` với `student` / `demo123`, lưu vào biến shell `$TOKEN` (không in token ra).

```
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Authentication required. Include: Authorization: Bearer <token>"}

$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <TOKEN đã che>" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","usage":{"requests_remaining":9,"budget_remaining_usd":1.8e-05}}
```

JWT khác API key: token chứa `username`, `role`, thời hạn (60 phút) và được ký bằng `JWT_SECRET`. Server chỉ cần kiểm tra chữ ký, không cần tra database, và token tự hết hạn. Response còn có các security header (`x-frame-options: DENY`, `x-content-type-options: nosniff`…).

### Exercise 4.3: Rate limiting (user `student`: 10 req / 60 giây, sliding window)

```
$ for i in $(seq 1 12); do curl -s -o /dev/null -w "Request $i: %{http_code}\n" ... ; done
Request 1: 200
Request 2: 200
Request 3: 200
Request 4: 200
Request 5: 200
Request 6: 200
Request 7: 200
Request 8: 200
Request 9: 200
Request 10: 429
Request 11: 429
Request 12: 429
```

(Request 1–9 vì 1 lượt đã dùng ở Ex 4.2.)

```
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
retry-after: 37
{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":37}}
```

Thuật toán sliding window: mỗi user có một `deque` timestamp, bỏ các timestamp cũ hơn 60 giây, nếu còn ≥ 10 thì trả 429 kèm `Retry-After` để client biết khi nào thử lại.

### Exercise 4.4: Cost guard

```
$ curl -s http://localhost:8000/me/usage -H "Authorization: Bearer <TOKEN đã che>"
{"user_id":"student","date":"2026-11-26","requests":10,"input_tokens":20,"output_tokens":296,"cost_usd":0.000181,"budget_usd":1.0,"budget_remaining_usd":0.999819,"budget_used_pct":0.0}
```

Cách hoạt động (`production/cost_guard.py`):

1. **Trước khi gọi LLM**, `check_budget()`: user đã tiêu ≥ $1/ngày → **402**; tổng toàn hệ thống ≥ $10/ngày → **503**.
2. **Sau khi gọi LLM**, `record_usage()` cộng chi phí theo input/output token.
3. Dùng ≥ 80% budget → log cảnh báo.
4. Rate limit đứng trước cost guard: 4 request bị 429 không được tính tiền (`/me/usage` chỉ ghi 10 request).

Rate limit bảo vệ **tốc độ** (chống spam/DoS), cost guard bảo vệ **tiền** (một user gọi chậm nhưng liên tục cả ngày vẫn có thể đốt hết budget). Cần cả hai.

**Hạn chế:** usage và rate-limit window lưu trong RAM → restart là mất, chạy nhiều instance thì mỗi instance đếm riêng (user được gấp N lần quota). Part 6 phải chuyển sang Redis.

**Bug phát hiện:** `/ask` trả `budget_remaining_usd: 1.8e-05`, thực chất là số tiền đã tiêu (`app.py` dòng 160 trả `usage.total_cost_usd`). Giá trị đúng nằm ở `/me/usage`: `0.999819`.

## Part 5: Scaling & Reliability

### Exercise 5.1: Health check & Readiness (`05-scaling-reliability/develop`)

```
$ curl http://localhost:8000/health
{"status":"ok","uptime_seconds":30.8,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:34:34.924091+00:00","checks":{"memory":{"status":"ok","used_percent":78.3}}}

$ curl http://localhost:8000/ready
{"ready":true,"in_flight_requests":1}

$ curl -X POST "http://localhost:8000/ask?question=hello"
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}
```

- **Liveness (`/health`)**: "process còn sống không?". Không trả 200 → platform **restart** container.
- **Readiness (`/ready`)**: "đã nhận traffic được chưa?". Trả 503 khi đang khởi động hoặc đang tắt → load balancer **ngừng gửi request** vào instance đó nhưng không restart.
- Tách hai endpoint để instance đang bận khởi động không bị giết oan, và instance đang tắt không nhận thêm request mới.
- `in_flight_requests: 1` vì middleware `track_requests` đếm cả chính request `/ready` trước khi xử lý.

### Exercise 5.2: Graceful shutdown

Gửi 2 request (mỗi cái ~3 giây), 0.5 giây sau gửi SIGTERM:

```
$ PID=$(lsof -t -i :8000 -sTCP:LISTEN)
$ curl -s -w " → HTTP %{http_code}\n" -X POST "http://localhost:8000/ask?question=hello" &
$ curl -s -w " → HTTP %{http_code}\n" -X POST "http://localhost:8000/ask?question=hello" &
$ sleep 0.5 && kill -TERM $PID
$ wait
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."} → HTTP 200
{"answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận."} → HTTP 200
```

Log server: `INFO Received signal 15 — uvicorn will handle graceful shutdown`. Sau đó process tự thoát (cổng 8000 trống).

Flow: SIGTERM → uvicorn ngừng nhận kết nối mới → `lifespan` shutdown đặt `_is_ready = False` (`/ready` → 503) → chờ `_in_flight_requests` về 0 (tối đa 30 giây) → tắt. Kết quả: **cả 2 request đang chạy đều trả 200**, không bị cắt. Đây là điều kiện để deploy/scale-down không làm user gặp lỗi.

### Exercise 5.3: Stateless design

Bản develop giữ state trong RAM (`_is_ready`, `_in_flight_requests`), nên khi chạy nhiều instance, mỗi instance có state riêng. Nếu conversation history cũng nằm trong RAM, user hỏi ở instance A rồi hỏi tiếp ở instance B thì B không biết gì; instance bị restart là mất hết.

Bản production (`production/app.py`) đưa state ra **Redis**:

- `save_session()` / `load_session()` lưu key `session:<session_id>` với TTL 3600 giây.
- `append_to_history()` đọc session từ Redis, thêm message, ghi lại.
- Mỗi response trả `served_by: INSTANCE_ID` để thấy instance nào xử lý.

→ Instance nào cũng phục vụ được bất kỳ request nào; thêm/bớt/restart instance không mất dữ liệu.

### Exercise 5.4: Load-balanced stack

```
$ docker compose -p k5-day14-scaling up -d --build --scale agent=3
$ docker compose -p k5-day14-scaling ps
k5-day14-scaling-agent-1   Up (healthy)   8000/tcp
k5-day14-scaling-agent-2   Up (healthy)   8000/tcp
k5-day14-scaling-agent-3   Up (healthy)   8000/tcp
k5-day14-scaling-nginx-1   Up             0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1   Up (healthy)   6379/tcp
```

```
Client ──► Nginx (:8080) ──┬──► agent-1 ─┐
                           ├──► agent-2 ─┼──► Redis (:6379)
                           └──► agent-3 ─┘
```

### Exercise 5.5: Test stateless (`python test_stateless.py`)

```
Request 1: [instance-7d3b97]  Q: What is Docker?
Request 2: [instance-d4b412]  Q: Why do we need containers?
Request 3: [instance-ce2767]  Q: What is Kubernetes?
Request 4: [instance-7d3b97]  Q: How does load balancing work?
Request 5: [instance-d4b412]  Q: What is Redis used for?

Instances used: {'instance-ce2767', 'instance-7d3b97', 'instance-d4b412'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```

**Giải thích:** Nginx chia request theo round-robin (7d3b97 → d4b412 → ce2767 → lặp lại), nên 5 request trong cùng một session đi qua cả 3 instance. History vẫn đủ 10 message (5 user + 5 assistant) vì mọi instance đọc/ghi cùng một key trong Redis. Nếu history nằm trong RAM, mỗi instance chỉ thấy phần của mình (1–2 câu).

## Part 6: Final Project

### Output `python check_production_ready.py --public-url https://agent-production-cd50a0bd.up.railway.app` (bản đầy đủ, có Docker, trong `06-lab-complete/`)

```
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

44/44 checks (so với 43 khi chưa có `--public-url`): thêm check `GET <URL>/health → 200`. Trên macOS cần đặt `SSL_CERT_FILE=/etc/ssl/cert.pem`, nếu không Python báo `CERTIFICATE_VERIFY_FAILED` dù URL vẫn trả 200.

Chi tiết đáng chú ý: image 238 MB; `docker stop` exit code 0 sau 1.4s; 429 sau đúng 5 request với `RATE_LIMIT_PER_MINUTE=5` và vẫn 429 sau khi restart agent (state trong Redis).

### Kiểm tra xử lý lỗi (tự chạy thêm)

| Input `POST /ask` (có key) | Kết quả |
|---|---|
| `{"question":"   "}` | 422 `String should have at least 1 character` |
| `{}` | 422 `Field required` |
| `not json` | 422 `JSON decode error` |
| Redis không kết nối được | 503 `{"detail":"Storage unavailable, try again later"}`, log JSON `redis_error`, không lộ stack trace |
| Đặt `REDIS_URL` nhưng để rỗng | App vẫn khởi động, `/health` 200, `/ready` 503. Trước khi sửa `config.py` thì crash lúc import (lỗi gặp khi deploy, xem Part 3) |

### Thiết kế chính

- **Thứ tự trong `/ask`:** auth (401) → rate limit (429) → budget (402) → gọi LLM → `record_cost`. Request bị chặn sớm không tốn chi phí LLM.
- **`/health` vs `/ready`:** `/health` không phụ thuộc Redis (Redis chết không làm container bị restart oan); `/ready` ping Redis, lỗi → 503 để load balancer ngừng gửi traffic.
- **Stateless:** rate limit dùng Redis sorted set (sliding window 60s, key là hash SHA-256 của API key); cost cộng dồn bằng `INCRBYFLOAT` vào key `cost:YYYY-MM-DD`. Hai worker và mọi instance dùng chung state, restart không mất.
- **Auth:** thiếu hoặc sai key đều 401 (khác Part 4 trả 403 khi sai key); so sánh bằng `hmac.compare_digest`; server không đặt key thì từ chối tất cả.
- **Logging:** `JsonFormatter` cấu hình trước khi import module khác (tránh lỗi đã thấy ở Part 1), không log API key.
- **Graceful shutdown:** để uvicorn xử lý SIGTERM (không tự đăng ký handler), dọn dẹp trong `lifespan`. Dockerfile dùng `exec uvicorn` để uvicorn là PID 1 nhận SIGTERM.
- **Docker:** multi-stage `python:3.11-slim`, user non-root, `HEALTHCHECK`, chỉ copy `app/` và `utils/`, lắng nghe `${PORT:-8000}`.

---

## AI log

| Lần | Hỏi AI (Claude Code) | Nhận được | Tôi tự kiểm tra thế nào |
|---|---|---|---|
| 1 | Kiểm tra môi trường CP0 | Phát hiện Docker chưa bật, Python mặc định là 3.9 | Tự bật Docker, chạy lại `docker run hello-world` |
| 2 | Lỗi `ModuleNotFoundError: fastapi` | Phát hiện `.venv` bị lẫn Python 3.11 (Anaconda) và 3.12; hướng dẫn xoá rồi tạo lại venv | Tạo lại venv, chạy `which python` và `python --version` để xác nhận |
| 3 | Hướng dẫn Part 1 | Gợi ý danh sách anti-pattern kèm số dòng và các lệnh chạy | Tự chạy cả 2 bản, mở `develop/app.py` dò lại từng dòng |
| 4 | Soạn nháp Part 1 | Bản nháp dựa trên output tôi đã chạy | Đọc lại, kiểm tra mọi output khớp terminal của tôi |
| 5 | Hướng dẫn Part 2, lỗi Docker 500 và `Connection reset` | Restart Docker Desktop; chờ app khởi động rồi curl lại; soạn nháp Part 2 từ output tôi chạy | Tự đo size bằng `docker images`, tự tính %, đối chiếu output `ps`/`curl` |
| 6 | Hướng dẫn Part 4; lỗi cổng 8000 đang chạy nhầm app Part 1 | Tắt app cũ, chạy lại đúng app Part 4; soạn nháp Part 4 | Tự chạy lại toàn bộ lệnh, đối chiếu mã 401/200/429 và số liệu `/me/usage` |
| 7 | Hướng dẫn Part 5; soạn nháp Part 5 | Lệnh test health/ready, SIGTERM, scale 3 instance; bản nháp từ output tôi chạy | Tự chạy health/ready, SIGTERM test, scale 3 instance, đối chiếu `served_by` và số message |
| 8 | Gợi ý code Part 6 (`06-lab-complete/`: 6 file `app/*.py` + Dockerfile, compose, .dockerignore, .env.example, railway.toml, render.yaml) | Code do AI gợi ý khung theo 2 đợt, kèm giải thích từng file; tôi duyệt từng đợt trước khi ghi | Chạy `check_production_ready.py` bản đầy đủ → PASS 12/12; tự thử input sai (422) và Redis chết (503); đọc lại từng file để giải thích được thứ tự 401→429→402, `/health` vs `/ready`, `exec` trong CMD |
| 9 | Debug CP6: Redis không kết nối được trên Railway | AI đọc log và biến môi trường qua Railway CLI, tìm ra 2 lỗi nối tiếp: `REDIS_URL` rỗng làm app crash, và service Redis bị ghi đè bằng code agent. Đề xuất sửa 1 dòng `config.py` và lệnh tạo lại Redis | Tôi tự đặt biến, xoá và tạo lại Redis trên Railway; chạy 4 lệnh CP6 (200/200/401/200) và `check_production_ready.py --public-url` bản đầy đủ → PASS 12/12 · 44/44 |
| 10 | Làm Part 7 (CP7, CP8): load test, eval, Docker observability stack, thí nghiệm A–E | AI đề xuất và chạy từng bước theo yêu cầu của tôi: load test, eval, stack Prometheus/Grafana/Jaeger, thí nghiệm A–E; tìm 2 lỗi trong code mẫu (Dockerfile sai home của user `agent` làm agent crash; `docker compose run locust` tự bật thêm agent làm sai benchmark scale, sửa bằng `--no-deps`); chụp 3 ảnh Prometheus/Jaeger; soạn nháp `BENCHMARK_REPORT.md` từ file JSON/CSV | Tôi xem và duyệt từng bước, tự chụp ảnh Grafana, đối chiếu số liệu trong báo cáo với `reports/*.json` và `benchmark-results/*.csv`, kiểm tra lại trang Alerts |
| 11 | Rà lại bài theo `RUBRIC.md`; chạy lại stack để trả lời Exercise 7.4 | AI phát hiện thiếu câu trả lời 7.4, chạy stack 2 agent + Locust 30 user, lấy p95/avg, req/s theo instance, tokens/s bằng query PromQL của dashboard, `curl /metrics` qua Nginx; soạn nháp câu trả lời | Tôi đối chiếu số với Prometheus lúc đo và đọc lại `nginx.conf`, cấu hình panel Tokens/s (xếp chồng) |

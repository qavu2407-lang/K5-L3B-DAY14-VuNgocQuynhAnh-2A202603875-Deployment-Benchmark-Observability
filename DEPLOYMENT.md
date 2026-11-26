# Deployment Information

## Public URL
https://agent-production-cd50a0bd.up.railway.app

## Platform
Railway (region `sfo`). Project gồm 2 service: `agent` (build từ `06-lab-complete/Dockerfile`) và `Redis-rzY-` (Railway Redis, image `redis:8.2`, có volume).

Deploy từ thư mục `06-lab-complete/`:

```bash
railway up --service agent
```

## Test Commands

Đặt `BASE=https://agent-production-cd50a0bd.up.railway.app` và `AGENT_API_KEY` là key đã đặt trên Railway.

```bash
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" -d '{"question":"Hello"}'   # 200
```

Kết quả đã chạy: `200 / 200 / 401 / 200`.

### Health Check
```bash
curl https://agent-production-cd50a0bd.up.railway.app/health
# {"status":"ok","uptime_seconds":47.6,"environment":"production"}
```

### API Test (with authentication)
```bash
curl -X POST https://agent-production-cd50a0bd.up.railway.app/ask \
  -H "X-API-Key: $AGENT_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test", "question": "Hello"}'
# {"question":"Hello","answer":"Tôi là AI agent được deploy lên cloud. Câu hỏi của bạn đã được nhận.","cost_usd":9.15e-06}
```

`python check_production_ready.py --public-url https://agent-production-cd50a0bd.up.railway.app` → tiêu chí 12 ✅ (`GET /health → 200`).

## Environment Variables Set (service `agent`, đặt bằng `railway variables`, không ghi trong code)
- `AGENT_API_KEY`: secret, chỉ có trên Railway
- `REDIS_URL` = `${{Redis-rzY-.REDIS_URL}}` (Railway tự điền URL nội bộ `redis-rzy.railway.internal:6379`)
- `ENVIRONMENT=production`
- `RATE_LIMIT_PER_MINUTE=10`
- `DAILY_BUDGET_USD=1.0`
- `PORT`: Railway tự cấp, app đọc qua `${PORT:-8000}`
- `LOG_LEVEL`: không đặt, dùng mặc định `INFO`

## Screenshots
- [Deployment dashboard](screenshots/dashboard.png)
- [Service running](screenshots/running.png)
- [Test results](screenshots/test.png)

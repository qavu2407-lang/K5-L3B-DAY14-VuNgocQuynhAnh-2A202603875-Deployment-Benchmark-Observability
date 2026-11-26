"""Production AI Agent — Part 6 Final Project."""
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import redis
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings


# ── Structured logging: mỗi dòng log là 1 JSON object ──
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "lvl": record.levelname,
            "event": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
logger = logging.getLogger("agent")
logger.setLevel(settings.log_level)
logger.addHandler(_handler)
logger.propagate = False


def log_event(event: str, level: int = logging.INFO, **fields) -> None:
    logger.log(level, event, extra={"fields": fields})


# Import sau khi logging đã cấu hình xong (bài học Part 1)
from app.auth import verify_api_key          # noqa: E402
from app.cost_guard import check_budget, record_cost  # noqa: E402
from app.rate_limiter import check_rate_limit  # noqa: E402
from app.redis_client import r, redis_healthy  # noqa: E402
from utils.mock_llm import ask as llm_ask      # noqa: E402

START_TIME = time.time()


# ── Graceful shutdown ──
# uvicorn tự bắt SIGTERM: ngừng nhận kết nối mới, chờ request đang chạy xong,
# rồi mới chạy phần sau `yield`. Không tự đăng ký signal handler để khỏi đè handler của uvicorn.
@asynccontextmanager
async def lifespan(app: FastAPI):
    log_event("startup", environment=settings.environment)
    yield
    log_event("shutdown")
    r.close()


app = FastAPI(title="Production AI Agent", lifespan=lifespan)


@app.middleware("http")
async def access_log(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    log_event("request", method=request.method, path=request.url.path,
              status=response.status_code, ms=round((time.perf_counter() - start) * 1000, 1))
    return response


# ── Xử lý lỗi: trả JSON rõ ràng, không lộ stack trace cho client ──
@app.exception_handler(redis.RedisError)
async def storage_unavailable(request: Request, exc: redis.RedisError):
    log_event("redis_error", logging.ERROR, path=request.url.path, error=type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Storage unavailable, try again later"})


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.exception("unhandled_error", extra={"fields": {"path": request.url.path}})
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: str | None = Field(default=None, max_length=100)


@app.get("/health")
def health():
    """Liveness: luôn 200 khi process còn sống — KHÔNG phụ thuộc Redis."""
    return {"status": "ok", "uptime_seconds": round(time.time() - START_TIME, 1),
            "environment": settings.environment}


@app.get("/ready")
def ready():
    """Readiness: 503 khi Redis không kết nối được → load balancer ngừng gửi traffic."""
    if not redis_healthy():
        return JSONResponse(status_code=503, content={"ready": False, "redis": "unreachable"})
    return {"ready": True}


def _estimate_tokens(text: str) -> int:
    # ponytail: đếm theo từ, LLM thật dùng tokenizer (≈ 1.3 token/từ) hoặc số token API trả về
    return max(1, len(text.split()))


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    check_rate_limit(api_key)     # 429 — chặn trước để request spam không tốn tiền
    check_budget()                # 402 — kiểm tra trước khi gọi LLM
    answer = llm_ask(body.question)
    cost = record_cost(_estimate_tokens(body.question), _estimate_tokens(answer))
    return {"question": body.question, "answer": answer, "cost_usd": round(cost, 8)}

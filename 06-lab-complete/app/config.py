"""Config — 12-Factor: mọi cấu hình đọc từ biến môi trường."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    port: int = int(os.getenv("PORT", "8000"))
    environment: str = os.getenv("ENVIRONMENT", "development")
    agent_api_key: str = os.getenv("AGENT_API_KEY", "")
    # `or`: biến đặt nhưng rỗng (REDIS_URL=) cũng về mặc định, tránh crash lúc import
    redis_url: str = os.getenv("REDIS_URL") or "redis://localhost:6379/0"
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "10"))
    daily_budget_usd: float = float(os.getenv("DAILY_BUDGET_USD", "1.0"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()

# Fail fast: production mà quên đặt key thì không cho khởi động
if settings.environment == "production" and not settings.agent_api_key:
    raise RuntimeError("AGENT_API_KEY must be set when ENVIRONMENT=production")

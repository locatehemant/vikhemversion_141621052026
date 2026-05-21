from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    app_name: str = "Trading Bot"
    debug: bool = False
    environment: str = "development"  # "development" | "production"

    # ── Database ──────────────────────────────────────────────────────────────
    database_url: str = (
        "postgresql+asyncpg://tradingbot:tradingbot@localhost:5432/tradingbot"
    )

    # ── Redis / Celery ────────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"

    # ── JWT ───────────────────────────────────────────────────────────────────
    # algorithm is intentionally NOT configurable — hardcoded in security.py (S-8)
    secret_key: str = "CHANGE_ME_IN_PRODUCTION"
    access_token_expire_minutes: int = 480  # 8 hours — one trading session

    # ── AES-256 encryption key for broker API secrets ─────────────────────────
    encryption_key: str = "CHANGE_ME_32_BYTE_HEX"

    # ── Zerodha Kite Connect ──────────────────────────────────────────────────
    kite_api_key: str = ""
    kite_api_secret: str = ""
    kite_redirect_url: str = "https://localhost/api/auth/kite/callback"
    kite_postback_url: str = ""  # e.g. https://bot.yourdomain.com/api/kite/postback

    # ── Public URL / Cloudflare Tunnel ────────────────────────────────────────
    public_base_url: str = ""  # e.g. https://bot.yourdomain.com
    cloudflare_tunnel_token: str = ""  # Optional — empty means tunnel disabled

    # ── Delta Exchange ────────────────────────────────────────────────────────
    delta_api_key: str = ""
    delta_api_secret: str = ""
    delta_base_url: str = "https://api.delta.exchange"

    # ── Dhan ────────────────────────────────────────────────────────────────
    dhan_client_id: str = ""
    dhan_access_token: str = ""

    # ── Telegram ──────────────────────────────────────────────────────────────
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # ── Risk defaults (can be overridden per strategy) ────────────────────────
    max_single_trade_pct: float = 0.05   # 5% of portfolio per trade
    max_instrument_pct: float = 0.20     # 20% of portfolio per instrument
    daily_sl_limit: int = 3              # halt after 3 SL hits in a day
    weekly_drawdown_pct: float = 0.08    # halt if 8% rolling-5-day drawdown
    monthly_drawdown_pct: float = 0.15   # halt if 15% calendar-month drawdown

    # ── First run admin ───────────────────────────────────────────────────────
    first_run_admin_username: str = ""
    first_run_admin_password: str = ""

    # ── Validators ────────────────────────────────────────────────────────────
    @field_validator("secret_key")
    @classmethod
    def require_strong_jwt_secret(cls, v: str) -> str:
        if v in ("CHANGE_ME_IN_PRODUCTION", "") or len(v) < 32:
            raise ValueError(
                "SECRET_KEY is not set or is too weak (minimum 32 characters). "
                "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()

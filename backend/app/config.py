from pathlib import Path

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "BallByAI"
    environment: str = "development"
    database_url: str = "sqlite+aiosqlite:///./ballbyai.db"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "local-development-only-secret-change-before-deployment"
    jwt_algorithm: str = "HS256"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    content_security_policy: str = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' http: https: ws: wss:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
    ai_provider: str = "gemini"
    ai_enabled: bool = False
    gemini_api_key: str = ""
    ai_model: str = "gemini-3.5-flash-lite"
    ai_base_url: str = "https://api.openai.com/v1"
    cricket_data_provider: str = "cricketdata"
    cricket_data_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("CRICKET_API_KEY", "CRICKET_DATA_API_KEY"),
    )
    cricket_data_base_url: str = "https://api.cricapi.com/v1"
    cricket_data_cache_seconds: int = 20
    app_public_url: str = ""
    admin_bootstrap_token: str = ""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.environment.lower() == "production":
            if len(self.jwt_secret) < 32 or self.jwt_secret == "local-development-only-secret-change-before-deployment":
                raise ValueError("JWT_SECRET must be at least 32 characters in production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("DATABASE_URL must use PostgreSQL in production")
            if not self.app_public_url.lower().startswith("https://"):
                raise ValueError("APP_PUBLIC_URL must use HTTPS in production")
            origins = [origin.strip().lower() for origin in self.cors_origins.split(",") if origin.strip()]
            if not origins or any(not origin.startswith("https://") for origin in origins):
                raise ValueError("CORS_ORIGINS must contain only HTTPS origins in production")
            csp = self.content_security_policy.lower()
            if "http://" in csp or "ws://" in csp:
                raise ValueError("CONTENT_SECURITY_POLICY must not allow insecure HTTP or WS sources in production")
            if self.ai_enabled and self.ai_provider.lower() == "gemini" and not self.gemini_api_key:
                raise ValueError("GEMINI_API_KEY is required when Gemini AI is enabled")
            if self.ai_provider.lower() not in {"gemini", "fallback"} and not self.ai_base_url.lower().startswith("https://"):
                raise ValueError("AI_BASE_URL must use HTTPS when an AI provider is enabled in production")
            if self.cricket_data_api_key and not self.cricket_data_base_url.lower().startswith("https://"):
                raise ValueError("CRICKET_DATA_BASE_URL must use HTTPS when configured in production")
        return self

settings = Settings()

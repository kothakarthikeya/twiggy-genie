"""Application configuration loaded from environment variables."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEV_DEFAULT_JWT_SECRET = "dev-only-change-me-in-env-twiggy-genie-secret"


class Settings(BaseSettings):
    """Central settings for the Twiggy Genie backend."""

    app_name: str = "Twiggy Genie API"
    environment: str = "development"  # "development" | "test" | "production"
    debug: bool = False
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie"
    high_value_order_threshold: int = 2000
    confirmation_expiry_minutes: int = 15
    jwt_secret_key: str = DEV_DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "twiggy-genie"
    jwt_token_ttl_minutes: int = 120
    # Disabled automatically in production to prevent unsigned X-User-Id spoofing.
    allow_header_user_id_auth: bool = True
    # Gemini AI Agent & MCP Server connection (never hardcode secrets!)
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    def validate_production_settings(self) -> None:
        """Fail fast on unsafe settings when ENVIRONMENT=production."""
        if not self.is_production:
            return
        if self.jwt_secret_key == DEV_DEFAULT_JWT_SECRET or len(self.jwt_secret_key) < 32:
            raise RuntimeError(
                "Unsafe production config: JWT_SECRET_KEY must be set to a random secret "
                "of at least 32 characters."
            )
        if self.database_url.strip().lower().startswith("sqlite"):
            raise RuntimeError(
                "Unsafe production config: SQLite is not permitted in production. "
                "Configure a PostgreSQL DATABASE_URL."
            )
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if "*" in origins:
            raise RuntimeError(
                "Unsafe production config: wildcard CORS_ORIGINS ('*') is not permitted "
                "with credentials enabled."
            )


settings = Settings()

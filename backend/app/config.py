from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEMO_FLORIST_ID = UUID("00000000-0000-0000-0000-000000000001")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_ignore_empty=True,
        extra="ignore",
    )
    app_mode: Literal["demo", "live"] = "demo"
    supabase_url: str = "http://127.0.0.1:54321"
    supabase_service_role_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    chat_model: str = "gemini-3.5-flash"
    openai_chat_model: str = "gpt-4o-mini"
    embedding_model: str = "gemini-embedding-2"
    image_model: str = "gemini-nano-banana-2.1"
    nano_banana_model: str = "gemini-nano-banana-2.1"
    openai_image_model: str = "gpt-image-1"
    generate_image_daily_cap: int = 20  # demo /generate page: images per day, whole server
    embedding_dimensions: int = 1536
    resend_api_key: str = ""
    public_app_url: str = "http://127.0.0.1:5173"
    florist_id: UUID = Field(default=DEMO_FLORIST_ID)
    florist_review_key: str = ""
    # Opt-in LangSmith tracing. Off unless the flag is true AND a key is set (see app/tracing.py).
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "floral-agent"
    signed_url_ttl_seconds: int = 3600

    @model_validator(mode="after")
    def require_live_credentials(self) -> "Settings":
        if self.app_mode != "live":
            return self
        missing = [
            name
            for name, value in (
                ("SUPABASE_URL", self.supabase_url),
                ("SUPABASE_SERVICE_ROLE_KEY", self.supabase_service_role_key),
            )
            if not value
        ]
        if not self.gemini_api_key and not self.openai_api_key:
            missing.append("GEMINI_API_KEY or OPENAI_API_KEY")
        if missing:
            raise ValueError(f"APP_MODE=live requires: {', '.join(missing)}")
        return self


settings = Settings()

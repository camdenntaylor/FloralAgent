from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )
    app_mode: Literal["demo"] = "demo"
    supabase_url: str = "http://127.0.0.1:54321"
    supabase_service_role_key: str = ""
    gemini_api_key: str = ""
    chat_model: str = ""
    embedding_model: str = ""
    image_model: str = ""
    resend_api_key: str = ""

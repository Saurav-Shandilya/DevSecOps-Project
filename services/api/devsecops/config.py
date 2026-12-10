from functools import lru_cache
from typing import Self
from urllib.parse import urlsplit

from pydantic import Field, PostgresDsn, RedisDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    database_url: PostgresDsn
    redis_url: RedisDsn
    public_origin: str
    session_hours: int = Field(12, ge=1, le=72)
    auth_attempts: int = Field(12, ge=5, le=100)
    auth_window_seconds: int = Field(900, ge=30, le=3600)

    @model_validator(mode="after")
    def validate_origin(self) -> Self:
        url = urlsplit(self.public_origin)
        if url.scheme != "https" or not url.hostname or (
            url.username or url.password or url.path or url.query or url.fragment
        ):
            raise ValueError("PUBLIC_ORIGIN must be an HTTPS origin without a trailing slash")
        return self


@lru_cache
def settings() -> Settings:
    return Settings()

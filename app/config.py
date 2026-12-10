from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr | None = None
    migration_database_url: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=list)
    max_request_bytes: int = Field(default=8 * 1024 * 1024, gt=0)
    openrouter_api_key: SecretStr | None = None
    recovery_webhook_url: SecretStr | None = None
    website_discovery_hosts: list[str] = Field(default_factory=list)

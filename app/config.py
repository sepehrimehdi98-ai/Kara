from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr | None = None
    migration_database_url: SecretStr | None = None
    cors_origins: list[str] = Field(default_factory=list)
    max_request_bytes: int = Field(default=8 * 1024 * 1024, gt=0)
    openrouter_api_key: SecretStr | None = None
    openrouter_rag_enabled: bool = False
    recovery_webhook_url: SecretStr | None = None
    website_discovery_hosts: list[str] = Field(default_factory=list)

    require_verified_email: bool = False
    identity_webhook_token: SecretStr | None = None
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_sender: str | None = Field(default=None, pattern=r"^[^\s@,<>]+@[^\s@,<>]+$")
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_security: Literal["starttls", "implicit"] = "starttls"
    smtp_ca_file: str | None = None

    @model_validator(mode="after")
    def validate_delivery_settings(self):
        if self.recovery_webhook_url:
            target = urlsplit(self.recovery_webhook_url.get_secret_value())
            if target.scheme != "https" or not target.hostname or target.username or target.password:
                raise ValueError("Identity webhook must use HTTPS and have no embedded credentials")
            if self.smtp_host or self.smtp_sender:
                raise ValueError("Select exactly one configured identity delivery transport")
        if bool(self.smtp_host) != bool(self.smtp_sender):
            raise ValueError("SMTP_HOST and SMTP_SENDER must be configured together")
        if bool(self.smtp_username) != bool(self.smtp_password):
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD must be configured together")
        return self

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = Field(min_length=1)


class Settings(DatabaseSettings):
    secret_key: SecretStr = Field(min_length=32)
    mock_totals_json: str | None = None
    session_cookie_secure: bool = False

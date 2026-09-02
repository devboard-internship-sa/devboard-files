from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.logging import logger


class Settings(BaseSettings):
    INTERNAL_SERVICE_SECRET: SecretStr = Field(..., min_length=32)

    DATABASE_URL: str = Field(..., min_length=1)
    DEVBOARD_ISSUE_TRACKER_URL: str = Field(..., min_length=1)

    MINIO_ENDPOINT: str
    MINIO_ACCESS_KEY: SecretStr
    MINIO_SECRET_KEY: SecretStr
    MINIO_BUCKET_NAME: str = Field(default="file-uploads", max_length=30)
    MINIO_SECURE: bool

    UPLOAD_URL_TTL_MIN: int = Field(default=15)
    DOWNLOAD_URL_TTL_MIN: int = Field(default=15)

    SQL_ECHO: bool = Field(default=False)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


try:
    settings = Settings()
except Exception as e:
    logger.exception(e)
    raise SystemExit(1)

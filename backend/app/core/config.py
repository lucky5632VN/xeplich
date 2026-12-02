from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Cấu hình ứng dụng đọc từ biến môi trường / file .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Hệ thống xếp thời khoá biểu"
    environment: str = "development"
    debug: bool = True

    database_url: str = "sqlite:///./timetable.db"

    jwt_secret: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=480, ge=1)

    cors_origins: str = "http://localhost:5173,https://stemhub-safety-db.web.app,https://stemhub-safety-db.firebaseapp.com"
    firebase_credentials_path: str | None = None
    firebase_credentials_json: str | None = None

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()

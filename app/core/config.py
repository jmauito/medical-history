from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/medical_history.db"

    # Sin valor por defecto a propósito: la app no arranca sin secreto.
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=60, ge=1, le=1440)

    admin_username: str = "admin"
    admin_password: str = Field(min_length=10, max_length=72)
    admin_nombre: str = "Administrador del sistema"


settings = Settings()

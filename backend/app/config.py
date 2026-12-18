from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://qazaq:qazaq@postgres:5432/qazaqtrip"
    redis_url: str = "redis://redis:6379/0"
    rabbitmq_url: str = "amqp://qazaq:qazaq@rabbitmq:5672/"
    jwt_secret: str = "change-this-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 120
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

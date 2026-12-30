from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    TEST_API_KEY: str | None = None
    ALLOW_LOCAL_URLS: bool = False  # ← new; default = block private IPs

    class Config:
        env_file = ".env"

settings = Settings()
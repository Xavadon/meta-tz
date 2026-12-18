from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://metacritic:change_me@postgres:5432/metacritic_ai"
    database_url_sync: str = "postgresql+psycopg://metacritic:change_me@postgres:5432/metacritic_ai"
    redis_url: str = "redis://redis:6379/0"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_whisper_model: str = "whisper-large-v3-turbo"
    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"

    crawl_batch_size: int = 20
    crawl_interval_minutes: int = 60
    metacritic_request_delay_min: float = 0.8
    metacritic_request_delay_max: float = 1.6
    metacritic_proxy_url: str = ""

    youtube_api_key: str = ""
    youtube_cookies_file: str = ""
    youtube_proxy_url: str = ""
    youtube_max_audio_seconds: int = 600


settings = Settings()

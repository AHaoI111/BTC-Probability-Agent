from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = Field(default="", repr=False)
    openai_model: str = "gpt-5-mini"
    model_provider: str = "openai"
    deepseek_api_key: str = Field(default="", repr=False)
    deepseek_model: str = "deepseek-v4-flash"
    deepseek_base_url: str = "https://api.deepseek.com"
    symbol: str = "BTCUSDT"
    horizon_minutes: int = Field(default=10, ge=1, le=60)
    run_interval_minutes: int = Field(default=10, ge=1, le=60)
    signal_mode: str = "event"
    market_stream_base_url: str = "wss://data-stream.binance.vision/stream"
    stream_window_seconds: int = Field(default=300, ge=60, le=1800)
    monitor_interval_seconds: float = Field(default=5.0, ge=1, le=60)
    signal_confirmation_count: int = Field(default=2, ge=1, le=10)
    candidate_score_threshold: float = Field(default=0.60, ge=0.1, le=1)
    min_signal_probability: float = Field(default=0.58, ge=0.5, le=0.95)
    signal_cooldown_seconds: int = Field(default=300, ge=0, le=3600)
    llm_evaluation_cooldown_seconds: int = Field(default=60, ge=0, le=3600)
    max_active_signals: int = Field(default=2, ge=1, le=20)
    binance_spot_base_url: str = "https://api.binance.com"
    binance_spot_fallback_url: str = "https://data-api.binance.vision"
    binance_futures_base_url: str = "https://fapi.binance.com"
    database_path: Path = Path("data/signals.db")
    log_level: str = "INFO"
    web_host: str = "127.0.0.1"
    web_port: int = Field(default=8000, ge=1, le=65535)
    request_timeout_seconds: float = Field(default=10.0, gt=0, le=60)

    @property
    def selected_model(self) -> str:
        return self.deepseek_model if self.model_provider.lower() == "deepseek" else self.openai_model

    @property
    def selected_api_key(self) -> str:
        return self.deepseek_api_key if self.model_provider.lower() == "deepseek" else self.openai_api_key


settings = Settings()

from pydantic_settings import BaseSettings
from typing import Optional
import os

# Set timezone to India
os.environ['TZ'] = 'Asia/Kolkata'

class Settings(BaseSettings):
    zerodha_api_key: str
    zerodha_api_secret: str
    zerodha_access_token: Optional[str] = None

    database_url: str = "sqlite:///./portfolio.db"

    trading_start_hour: int = 9
    trading_end_hour: int = 15
    polling_interval_minutes: int = 30

    alert_sound_enabled: bool = True
    alert_sound_file: str = "static/alert.wav"

    class Config:
        env_file = ".env"

settings = Settings()
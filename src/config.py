import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

REQUIRED_VARIABLES = (
    'TELEGRAM_BOT_TOKEN',
    'OPENWEATHER_API_KEY',
    'GROQ_API_KEY',
    'DB_NAME',
    'DB_USER',
    'DB_PASSWORD',
    'ADMIN_TELEGRAM_ID',
)


class Config:
    """Конфигурация приложения из переменных окружения"""

    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    OPENWEATHER_API_KEY = os.getenv('OPENWEATHER_API_KEY')
    GROQ_API_KEY = os.getenv('GROQ_API_KEY')

    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = int(os.getenv('DB_PORT', 5432))
    DB_NAME = os.getenv('DB_NAME')
    DB_USER = os.getenv('DB_USER')
    DB_PASSWORD = os.getenv('DB_PASSWORD')

    ADMIN_TELEGRAM_ID = int(os.getenv('ADMIN_TELEGRAM_ID', 0))

    GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
    GROQ_MODEL = os.getenv('GROQ_MODEL', 'openai/gpt-oss-120b')
    OPENWEATHER_FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"
    OPENWEATHER_GEO_URL = "https://api.openweathermap.org/geo/1.0/direct"

    BOT_NAME = "🎣 Прогноз клева"
    BOT_VERSION = "1.0"
    FORECAST_DAYS = int(os.getenv('FORECAST_DAYS', 5))
    FISHING_FORECAST_MAX_TOKENS = int(os.getenv('FISHING_FORECAST_MAX_TOKENS', 1500))

    @classmethod
    def validate(cls):
        """Проверка обязательных переменных окружения"""
        missing = [name for name in REQUIRED_VARIABLES if not getattr(cls, name)]
        if missing:
            raise ValueError(f"Отсутствуют обязательные переменные окружения: {', '.join(missing)}")

        logger.info("Конфигурация загружена: %s v%s", cls.BOT_NAME, cls.BOT_VERSION)


config = Config()

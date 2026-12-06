"""Прогноз погоды OpenWeather: загрузка, кэш и агрегация по дням"""
import asyncio
import logging
from typing import Dict, Optional

import aiohttp

from .config import config
from .forecast_utils import aggregate_forecast
from .http_client import http
from .utils import TTLCache

logger = logging.getLogger(__name__)

FORECAST_ENTRIES = 40  # 5 дней по 8 интервалов в сутки - максимум бесплатного прогноза
CACHE_TTL_SECONDS = 30 * 60

COUNTRY_NAMES = {
    'BY': 'Беларусь', 'RU': 'Россия', 'UA': 'Украина',
    'LT': 'Литва', 'LV': 'Латвия', 'PL': 'Польша',
    'EE': 'Эстония', 'MD': 'Молдова', 'KZ': 'Казахстан',
}


class WeatherService:
    def __init__(self):
        self._cache = TTLCache(maxsize=200, ttl_seconds=CACHE_TTL_SECONDS)

    async def get_forecast(self, lat: float, lon: float, name: str) -> Optional[Dict]:
        """Прогноз по дням для координат; возвращает None при ошибке"""
        key = (round(lat, 3), round(lon, 3))
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        params = {
            'lat': lat,
            'lon': lon,
            'appid': config.OPENWEATHER_API_KEY,
            'units': 'metric',
            'lang': 'ru',
            'cnt': FORECAST_ENTRIES,
        }

        try:
            async with http.session().get(config.OPENWEATHER_FORECAST_URL, params=params) as response:
                if response.status != 200:
                    logger.error("Ошибка OpenWeather forecast: HTTP %s", response.status)
                    return None
                data = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            logger.error("Ошибка запроса прогноза погоды: %s", e)
            return None

        try:
            days = aggregate_forecast(data)
        except (KeyError, IndexError, TypeError) as e:
            logger.error("Неожиданный формат прогноза погоды: %s", e)
            return None

        if not days:
            return None

        country = data.get('city', {}).get('country', '')
        result = {
            'location': f"{name}, {COUNTRY_NAMES.get(country, country)}".rstrip(', '),
            'forecast': days,
        }
        self._cache.set(key, result)
        return result

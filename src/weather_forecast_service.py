"""Получение и подготовка прогноза погоды для сценариев бота."""

from typing import Dict, Optional, Tuple

from .forecast_utils import slice_forecast
from .rate_limit import OPENWEATHER_REQUESTS_PER_MINUTE, rate_limit_message


class WeatherForecastService:
    def __init__(self, location_resolver, weather_service, limiter):
        self.location_resolver = location_resolver
        self.weather_service = weather_service
        self.limiter = limiter

    async def fetch(self, location: str, start_offset: int, days: int,
                    user_id: int) -> Tuple[Optional[Dict], Optional[str]]:
        wait = self.limiter.hit(user_id)
        if wait is not None:
            return None, rate_limit_message(
                OPENWEATHER_REQUESTS_PER_MINUTE, "прогноза погоды", wait
            )
        resolved = await self.location_resolver.resolve(location)
        if not resolved:
            return None, f"❌ Не удалось найти '{location}'. Проверьте название места."
        forecast = await self.weather_service.get_forecast(
            resolved['lat'], resolved['lon'], resolved['local_name']
        )
        if not forecast:
            return None, f"❌ Не удалось получить данные для '{location}'."
        picked = slice_forecast(forecast['forecast'], start_offset, days)
        if not picked:
            return None, f"❌ Не удалось подобрать прогноз по дате для '{location}'."
        return {'name': resolved['local_name'], 'location': forecast['location'],
                'forecast': picked}, None

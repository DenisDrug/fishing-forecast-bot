"""Пользовательский контекст с TTL-кэшем и PostgreSQL-хранилищем."""

import asyncio
import logging
from typing import Dict

logger = logging.getLogger(__name__)


class UserContextService:
    def __init__(self, database, cache):
        self._database = database
        self.cache = cache

    @property
    def database(self):
        return self._database() if callable(self._database) else self._database

    async def get(self, user_id: int) -> Dict:
        cached = self.cache.get(user_id)
        if cached is not None:
            return dict(cached)
        try:
            stored = await asyncio.to_thread(self.database.get_user_context, user_id)
        except Exception:
            logger.exception("Не удалось прочитать контекст пользователя из PostgreSQL")
            return {}
        if not stored:
            return {}
        self.cache.set(user_id, dict(stored))
        return stored

    async def save_weather(self, user_id: int, weather: Dict) -> None:
        first = weather['forecast'][0]
        context = await self.get(user_id)
        context['last_location'] = weather['name']
        context['last_weather'] = {
            'location': weather['location'], 'temp_min': first['temp_min'],
            'temp_max': first['temp_max'], 'conditions': first['weather'],
            'pressure': first['pressure'], 'wind_speed': first['wind_speed'],
            'date': first['date'],
        }
        self.cache.set(user_id, context)
        try:
            await asyncio.to_thread(self.database.save_user_context, user_id,
                                    context['last_location'], context['last_weather'])
        except Exception:
            logger.exception("Не удалось сохранить контекст пользователя в PostgreSQL")

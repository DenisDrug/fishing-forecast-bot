"""Подготовка данных пользователя при команде /start."""

import asyncio
import logging

from .history_service import user_data

logger = logging.getLogger(__name__)


class StartService:
    def __init__(self, database, context_cache):
        self._database = database
        self.context_cache = context_cache

    @property
    def database(self):
        return self._database() if callable(self._database) else self._database

    async def prepare(self, user) -> dict:
        self.context_cache.pop(user.id)
        try:
            await asyncio.to_thread(self.database.clear_user_context, user.id)
        except Exception:
            logger.exception("Не удалось очистить контекст пользователя в PostgreSQL")
        await asyncio.to_thread(self.database.save_user, user_data(user))
        return await asyncio.to_thread(self.database.get_user_stats, user.id)

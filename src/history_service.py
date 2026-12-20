"""Сохранение пользовательских запросов в историю."""

import asyncio
import logging

logger = logging.getLogger(__name__)


def user_data(user) -> dict:
    return {
        'telegram_id': user.id,
        'username': user.username,
        'first_name': user.first_name,
        'last_name': user.last_name,
    }


class HistoryService:
    def __init__(self, database):
        self._database = database

    @property
    def database(self):
        return self._database() if callable(self._database) else self._database

    async def save(self, user, region: str, response: str) -> None:
        try:
            user_db_id = await asyncio.to_thread(self.database.save_user, user_data(user))
            await asyncio.to_thread(self.database.save_forecast_request,
                                    user_db_id, region, response)
        except Exception:
            logger.exception("Не удалось сохранить запрос в историю")

    async def render(self, telegram_id: int, quality_icons: dict, escape) -> str:
        rows = await asyncio.to_thread(self.database.get_history, telegram_id, 10)
        if not rows:
            return ("📭 У вас еще нет истории запросов.\n"
                    "Напишите название региона, чтобы получить первый прогноз!")
        lines = ["📚 <b>История ваших запросов:</b>", ""]
        for index, row in enumerate(rows, 1):
            emoji = quality_icons.get(row['quality'], "🎣")
            lines += [f"{index}. <b>{escape(row['region'])}</b>",
                      f"   📅 {row['date']:%d.%m.%Y %H:%M}",
                      f"   {emoji} {escape(row['quality'] or 'Не оценено')}",
                      f"   🆔 #{row['id']}", ""]
        lines += [f"📊 <b>Всего запросов:</b> {len(rows)}",
                  f"👤 <b>ID пользователя:</b> {telegram_id}", "",
                  "<i>Чтобы повторить запрос, просто напишите название региона</i>"]
        return "\n".join(lines)

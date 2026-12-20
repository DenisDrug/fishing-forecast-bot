"""Бизнес-операции управления доступом пользователей."""

import asyncio

from .access import APPROVED, REJECTED


class AccessService:
    def __init__(self, database):
        self._database = database

    @property
    def database(self):
        return self._database() if callable(self._database) else self._database

    async def get(self, telegram_id: int):
        return await asyncio.to_thread(self.database.get_access, telegram_id)

    async def get_status(self, telegram_id: int):
        return await asyncio.to_thread(self.database.get_access_status, telegram_id)

    async def request_access(self, user_data: dict) -> bool:
        return await asyncio.to_thread(self.database.create_access_request, user_data)

    @staticmethod
    def status_message(status: str) -> str:
        if status is None:
            return ("⏳ Запрос на доступ отправлен администратору.\n"
                    "Ждите, пока вас одобрят.")
        if status == 'pending':
            return "⏳ Ваш запрос еще на рассмотрении. Ждите, пока вас одобрят."
        return "⛔ Администратор отказал в доступе к боту."

    async def delete(self, telegram_id: int) -> None:
        await asyncio.to_thread(self.database.delete_access, telegram_id)

    async def set_status(self, telegram_id: int, status: str, admin_id: int):
        if status not in (APPROVED, REJECTED):
            raise ValueError(f"Unsupported access status: {status}")
        await asyncio.to_thread(self.database.set_access_status, telegram_id, status, admin_id)
        return await self.get(telegram_id)

    async def perform_admin_action(self, action: str, telegram_id: int, admin_id: int):
        """Выполнить подтверждённое действие и вернуть статус, текст и toast."""
        if action == 'delete':
            await self.delete(telegram_id)
            return None, ("⛔ Ваш доступ к боту отключен администратором.\n"
                          "Чтобы снова получить доступ, напишите боту."), "Пользователь удален"
        status = APPROVED if action == 'approve' else REJECTED
        row = await self.set_status(telegram_id, status, admin_id)
        if status == APPROVED:
            return row, "✅ Администратор одобрил доступ. Можно пользоваться ботом: напишите город или вопрос.", "Пользователь одобрен"
        return row, "⛔ Администратор отказал в доступе к боту.", "Пользователю отказано"

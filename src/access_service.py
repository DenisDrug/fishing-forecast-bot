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

    async def delete(self, telegram_id: int) -> None:
        await asyncio.to_thread(self.database.delete_access, telegram_id)

    async def set_status(self, telegram_id: int, status: str, admin_id: int):
        if status not in (APPROVED, REJECTED):
            raise ValueError(f"Unsupported access status: {status}")
        await asyncio.to_thread(self.database.set_access_status, telegram_id, status, admin_id)
        return await self.get(telegram_id)

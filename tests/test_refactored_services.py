import asyncio
import unittest
from unittest.mock import AsyncMock

from tests import stubs  # noqa: F401
from src.access_service import AccessService
from src.message_pipeline import dispatch, prepare_message
from src.context_service import UserContextService


class AccessServiceTest(unittest.TestCase):
    def test_admin_approve_updates_status_and_returns_notice(self):
        class Database:
            def set_access_status(self, user_id, status, admin_id):
                self.status = status

            def get_access(self, user_id):
                return {'telegram_id': user_id, 'status': self.status}

        db = Database()
        row, notice, toast = asyncio.run(
            AccessService(db).perform_admin_action('approve', 17, 99)
        )
        self.assertEqual(row['status'], 'approved')
        self.assertIn('одобрил', notice)
        self.assertEqual(toast, 'Пользователь одобрен')

    def test_delete_removes_access_and_returns_notice(self):
        class Database:
            deleted = None

            def delete_access(self, user_id):
                self.deleted = user_id

        db = Database()
        row, notice, toast = asyncio.run(
            AccessService(db).perform_admin_action('delete', 17, 99)
        )
        self.assertIsNone(row)
        self.assertEqual(db.deleted, 17)
        self.assertIn('отключен', notice)
        self.assertEqual(toast, 'Пользователь удален')


class UserContextServiceTest(unittest.TestCase):
    def test_reads_database_on_cache_miss_then_caches_copy(self):
        class Cache:
            value = None
            def get(self, user_id): return self.value
            def set(self, user_id, value): self.value = value

        class Database:
            def get_user_context(self, user_id):
                return {'last_location': 'Лида', 'last_weather': None}

        service = UserContextService(Database(), Cache())
        result = asyncio.run(service.get(5))
        self.assertEqual(result['last_location'], 'Лида')
        self.assertEqual(service.cache.get(5), result)


class MessagePipelineTest(unittest.TestCase):
    def test_rejects_long_message_before_analysis(self):
        def analyzer(_):
            raise AssertionError('analyzer must not run')
        self.assertEqual(prepare_message('abc', 2, analyzer), (None, None, None, True))

    def test_dispatches_route_with_expected_arguments(self):
        async def run():
            fishing, weather, ai = AsyncMock(), AsyncMock(), AsyncMock()
            fallback = AsyncMock()
            await dispatch('ai_chat', object(), 'question', {'intent': 'general_question'},
                           fishing=fishing, weather=weather, ai_chat=ai, fallback=fallback)
            ai.assert_awaited_once()
            fishing.assert_not_awaited()
            weather.assert_not_awaited()
            fallback.assert_not_awaited()
        asyncio.run(run())

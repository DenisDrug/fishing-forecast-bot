import asyncio
import datetime
import types
import unittest
from unittest import mock

from tests import stubs  # noqa: F401  (заглушки, если пакеты не установлены)

from src import bot_handlers as bh
from src.access import callback

ADMIN_ID = 1000


class FakeDB:
    def __init__(self):
        self.access = {}
        self.context = {}
        self.context_reads = 0

    def get_access_status(self, telegram_id):
        return self.access.get(telegram_id, {}).get('status')

    def create_access_request(self, user):
        if user['telegram_id'] in self.access:
            return False
        self.access[user['telegram_id']] = {
            'telegram_id': user['telegram_id'],
            'status': 'pending',
            'username': user.get('username'),
            'first_name': user.get('first_name'),
            'last_name': None,
            'requested_at': datetime.datetime(2026, 12, 18, 10, 0),
        }
        return True

    def get_access(self, telegram_id):
        return self.access.get(telegram_id)

    def set_access_status(self, telegram_id, status, admin_id):
        if telegram_id not in self.access:
            return False
        self.access[telegram_id]['status'] = status
        return True

    def delete_access(self, telegram_id):
        return self.access.pop(telegram_id, None) is not None

    def list_access(self, limit=30):
        return list(self.access.values())[:limit]

    def save_user(self, user):
        return 1

    def get_user_stats(self, telegram_id):
        return None

    def get_history(self, telegram_id, limit=10):
        return []

    def save_forecast_request(self, *args, **kwargs):
        pass

    def save_user_context(self, telegram_id, last_location, last_weather):
        self.context[telegram_id] = {
            'last_location': last_location,
            'last_weather': dict(last_weather) if last_weather is not None else None,
        }

    def get_user_context(self, telegram_id):
        self.context_reads += 1
        stored = self.context.get(telegram_id)
        return dict(stored) if stored is not None else None

    def clear_user_context(self, telegram_id):
        self.context.pop(telegram_id, None)

    def close(self):
        pass


class FakeMessage:
    def __init__(self, text=None):
        self.text = text
        self.replies = []

    async def reply_text(self, text, parse_mode=None, reply_markup=None, **kwargs):
        self.replies.append(text)
        return FakeMessage()

    async def delete(self):
        pass


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, parse_mode=None, reply_markup=None):
        self.sent.append((chat_id, text, reply_markup))


class FakeQuery:
    def __init__(self, data, user_id):
        self.data = data
        self.from_user = types.SimpleNamespace(id=user_id)
        self.alerts = []
        self.edits = []

    async def answer(self, text=None, show_alert=False):
        self.alerts.append(text)

    async def edit_message_text(self, text, parse_mode=None, reply_markup=None):
        self.edits.append(text)


def make_user(user_id, name='Вася'):
    return types.SimpleNamespace(id=user_id, first_name=name, last_name=None,
                                 username='vasya', full_name=name)


def make_update(user_id, text=None):
    update = types.SimpleNamespace(
        effective_user=make_user(user_id),
        effective_chat=types.SimpleNamespace(id=user_id),
        message=FakeMessage(text) if text is not None else None,
    )
    return update


def make_callback_update(query):
    return types.SimpleNamespace(callback_query=query)


class AccessFlowTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(bh.config, 'ADMIN_TELEGRAM_ID', ADMIN_ID)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.bot = bh.FishingForecastBot()
        self.bot.db = FakeDB()
        self.context = types.SimpleNamespace(bot=FakeBot())

    def run_async(self, coro):
        return asyncio.run(coro)

    def admin_messages(self):
        return [(text, markup) for chat, text, markup in self.context.bot.sent if chat == ADMIN_ID]

    def user_messages(self, user_id):
        return [text for chat, text, _ in self.context.bot.sent if chat == user_id]

    def test_new_user_waits_and_admin_gets_buttons(self):
        update = make_update(50, "Лида")
        self.run_async(self.bot.handle_message(update, self.context))

        self.assertEqual(self.bot.db.get_access_status(50), 'pending')
        self.assertTrue(any('Ждите' in text for text in self.user_messages(50)))

        admin = self.admin_messages()
        self.assertEqual(len(admin), 1)
        buttons = [b.callback_data for row in admin[0][1].inline_keyboard for b in row]
        self.assertEqual(buttons, [callback('approve', 50), callback('reject', 50)])

    def test_pending_user_does_not_flood_admin_or_chat(self):
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))
        self.run_async(self.bot.handle_message(make_update(50, "Лида 2"), self.context))
        self.run_async(self.bot.handle_message(make_update(50, "Лида 3"), self.context))

        self.assertEqual(len(self.admin_messages()), 1)
        self.assertEqual(len(self.user_messages(50)), 1)

    def test_admin_approve_grants_access_and_notifies_user(self):
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        query = FakeQuery(callback('approve', 50), ADMIN_ID)
        self.run_async(self.bot.handle_callback(make_callback_update(query), self.context))

        self.assertEqual(self.bot.db.get_access_status(50), 'approved')
        self.assertIn('Пользователь одобрен', query.alerts)
        self.assertTrue(any('одобрил' in text for text in self.user_messages(50)))

    def test_admin_reject_then_delete(self):
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        self.run_async(self.bot.handle_callback(
            make_callback_update(FakeQuery(callback('reject', 50), ADMIN_ID)), self.context))
        self.assertEqual(self.bot.db.get_access_status(50), 'rejected')

        self.run_async(self.bot.handle_callback(
            make_callback_update(FakeQuery(callback('delete', 50), ADMIN_ID)), self.context))
        self.assertIsNone(self.bot.db.get_access_status(50))

    def test_non_admin_cannot_change_access(self):
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        query = FakeQuery(callback('approve', 50), 60)
        self.run_async(self.bot.handle_callback(make_callback_update(query), self.context))

        self.assertEqual(query.alerts, ["Недостаточно прав"])
        self.assertEqual(self.bot.db.get_access_status(50), 'pending')

    def test_non_admin_gets_no_users_menu(self):
        update = make_update(50, "/users")
        self.run_async(self.bot.users_command(update, self.context))

        self.assertEqual(update.message.replies, [])

    def test_admin_menu_lists_users(self):
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        update = make_update(ADMIN_ID, "/users")
        self.run_async(self.bot.users_command(update, self.context))

        self.assertIn("Управление доступом", update.message.replies[0])

    def test_admin_notification_failure_is_logged(self):
        class FailingBot(FakeBot):
            async def send_message(self, chat_id, text, parse_mode=None, reply_markup=None):
                if chat_id == ADMIN_ID:
                    raise bh.TelegramError("Forbidden: bot can't initiate conversation")
                await super().send_message(chat_id, text, parse_mode, reply_markup)

        context = types.SimpleNamespace(bot=FailingBot())
        with self.assertLogs('src.bot_handlers', level='ERROR') as logs:
            self.run_async(self.bot.handle_message(make_update(50, "Лида"), context))

        self.assertIn('/start', logs.output[0])
        user_texts = [text for chat, text, _ in context.bot.sent if chat == 50]
        self.assertTrue(any('Ждите' in text for text in user_texts))


if __name__ == '__main__':
    unittest.main()

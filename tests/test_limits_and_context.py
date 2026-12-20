import asyncio
import types
import unittest
from unittest import mock

from tests import stubs  # noqa: F401  (заглушки, если пакеты не установлены)
from tests.test_bot_handlers import FakeBot, FakeDB, make_update

from src import bot_handlers as bh


def make_weather():
    return {
        'name': 'Лида',
        'location': 'Лида, Беларусь',
        'forecast': [{
            'date': '2026-12-20',
            'temp_min': -2,
            'temp_max': 1,
            'weather': 'снег',
            'pressure': 750,
            'humidity': 85,
            'wind_speed': 3,
            'precipitation': 1,
        }],
    }


class BotTestCase(unittest.TestCase):
    def setUp(self):
        self.bot = bh.FishingForecastBot()
        self.bot.db = FakeDB()
        self.approve(50)
        self.context = types.SimpleNamespace(bot=FakeBot())

    def approve(self, user_id):
        self.bot.db.access[user_id] = {'status': 'approved'}

    def run_async(self, coro):
        return asyncio.run(coro)

    def configure_weather(self, bot=None):
        bot = bot or self.bot
        bot.location_resolver.resolve = mock.AsyncMock(return_value={
            'lat': 53.9, 'lon': 25.3, 'local_name': 'Лида',
        })
        bot.weather_service.get_forecast = mock.AsyncMock(return_value=make_weather())
        return bot


class MessageLengthTest(BotTestCase):
    def test_message_longer_than_limit_is_rejected_without_processing(self):
        with mock.patch.object(bh, 'analyze') as analyze:
            update = make_update(50, "а" * (bh.MAX_MESSAGE_LENGTH + 1))
            self.run_async(self.bot.handle_message(update, self.context))

        analyze.assert_not_called()
        self.assertEqual(len(update.message.replies), 1)
        self.assertIn(str(bh.MAX_MESSAGE_LENGTH), update.message.replies[0])
        self.assertIn("слишком длинное", update.message.replies[0].lower())

    def test_message_of_exact_limit_is_processed(self):
        text = "а" * bh.MAX_MESSAGE_LENGTH
        analysis = {'intent': 'weather', 'location': None, 'time_period': 'today', 'days': 1}
        with mock.patch.object(bh, 'analyze', return_value=analysis) as analyze:
            update = make_update(50, text)
            self.run_async(self.bot.handle_message(update, self.context))

        analyze.assert_called_once_with(text)
        self.assertFalse(any("слишком длинное" in reply.lower()
                             for reply in update.message.replies))
        self.assertTrue(any("Напишите название города" in reply
                            for reply in update.message.replies))


class WeatherRateLimitTest(BotTestCase):
    def test_weather_requests_limited_to_10_per_minute_per_user(self):
        self.configure_weather()
        for _ in range(bh.OPENWEATHER_REQUESTS_PER_MINUTE):
            update = make_update(50, "Лида")
            self.run_async(self.bot.handle_message(update, self.context))
            self.assertTrue(any("Прогноз погоды" in reply for reply in update.message.replies))

        blocked = make_update(50, "Лида")
        self.run_async(self.bot.handle_message(blocked, self.context))
        self.assertTrue(any("Слишком много запросов" in reply
                            for reply in blocked.message.replies))
        self.assertTrue(any("10" in reply for reply in blocked.message.replies))
        self.assertEqual(self.bot.weather_service.get_forecast.await_count, 10)

    def test_other_user_is_not_blocked(self):
        self.configure_weather()
        self.approve(51)
        for _ in range(bh.OPENWEATHER_REQUESTS_PER_MINUTE):
            self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        update = make_update(51, "Лида")
        self.run_async(self.bot.handle_message(update, self.context))
        self.assertTrue(any("Прогноз погоды" in reply for reply in update.message.replies))
        self.assertEqual(self.bot.weather_service.get_forecast.await_count, 11)

    def test_weather_limit_does_not_block_ai_chat_for_same_user(self):
        self.configure_weather()
        for _ in range(bh.OPENWEATHER_REQUESTS_PER_MINUTE):
            self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            update = make_update(50, "Как ловить щуку?")
            self.run_async(self.bot.handle_message(update, self.context))

        answer.assert_awaited_once()
        self.assertIn("Совет", update.message.replies)


class GroqRateLimitTest(BotTestCase):
    def test_ai_chat_limited_to_5_per_minute_per_user(self):
        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            for _ in range(bh.GROQ_REQUESTS_PER_MINUTE):
                update = make_update(50, "Как ловить щуку?")
                self.run_async(self.bot.handle_message(update, self.context))
                self.assertIn("Совет", update.message.replies)

            blocked = make_update(50, "Как ловить щуку?")
            self.run_async(self.bot.handle_message(blocked, self.context))

        self.assertEqual(answer.await_count, 5)
        self.assertTrue(any("Слишком много запросов" in reply
                            for reply in blocked.message.replies))
        self.assertTrue(any("5" in reply for reply in blocked.message.replies))

    def test_other_user_is_not_blocked(self):
        self.approve(51)
        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            for _ in range(bh.GROQ_REQUESTS_PER_MINUTE):
                self.run_async(
                    self.bot.handle_message(make_update(50, "Как ловить щуку?"), self.context)
                )

            update = make_update(51, "Как ловить щуку?")
            self.run_async(self.bot.handle_message(update, self.context))

        self.assertIn("Совет", update.message.replies)
        self.assertEqual(answer.await_count, 6)

    def test_groq_limit_does_not_block_weather_for_same_user(self):
        self.configure_weather()
        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            for _ in range(bh.GROQ_REQUESTS_PER_MINUTE):
                self.run_async(
                    self.bot.handle_message(make_update(50, "Как ловить щуку?"), self.context)
                )

        update = make_update(50, "Лида")
        self.run_async(self.bot.handle_message(update, self.context))
        self.assertTrue(any("Прогноз погоды" in reply for reply in update.message.replies))

    def test_fishing_forecast_shares_groq_limit(self):
        self.bot._fetch_weather = mock.AsyncMock(return_value=(make_weather(), None))
        self.bot.fishing_forecaster.analyze = mock.AsyncMock(return_value="Клев 5/10")

        for _ in range(bh.GROQ_REQUESTS_PER_MINUTE):
            update = make_update(50, "Какой клев в Лиде?")
            self.run_async(self.bot.handle_message(update, self.context))
            self.assertTrue(any("Клев 5/10" in reply for reply in update.message.replies))

        blocked = make_update(50, "Какой клев в Лиде?")
        self.run_async(self.bot.handle_message(blocked, self.context))
        self.assertEqual(self.bot.fishing_forecaster.analyze.await_count, 5)
        self.assertTrue(any("Слишком много запросов" in reply
                            for reply in blocked.message.replies))

        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            chat = make_update(50, "Как ловить щуку?")
            self.run_async(self.bot.handle_message(chat, self.context))
        answer.assert_not_awaited()
        self.assertTrue(any("Слишком много запросов" in reply
                            for reply in chat.message.replies))


class PersistedContextTest(BotTestCase):
    def test_weather_context_saved_to_postgres_and_restored_after_restart(self):
        self.configure_weather()
        update = make_update(50, "Лида")
        self.run_async(self.bot.handle_message(update, self.context))

        stored = self.bot.db.context.get(50)
        self.assertIsNotNone(stored)
        self.assertEqual(stored['last_location'], 'Лида')
        self.assertEqual(stored['last_weather']['location'], 'Лида, Беларусь')
        self.assertEqual(stored['last_weather']['temp_min'], -2)
        self.assertEqual(stored['last_weather']['conditions'], 'снег')

        restarted = bh.FishingForecastBot()
        restarted.db = self.bot.db
        fetch = mock.AsyncMock(return_value=(make_weather(), None))
        restarted._fetch_weather = fetch
        restarted.fishing_forecaster.analyze = mock.AsyncMock(return_value="Клев 5/10")

        update = make_update(50, "Какой клев завтра?")
        self.run_async(restarted.handle_message(update, self.context))

        fetch.assert_awaited_once()
        self.assertEqual(fetch.await_args.args[0], 'Лида')
        self.assertTrue(any("Клев 5/10" in reply for reply in update.message.replies))

    def test_ai_chat_uses_weather_restored_from_postgres(self):
        self.configure_weather()
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))

        restarted = bh.FishingForecastBot()
        restarted.db = self.bot.db
        answer = mock.AsyncMock(return_value="Совет")
        with mock.patch.object(bh, 'answer_question', answer):
            update = make_update(50, "На что ловить при такой температуре?")
            self.run_async(restarted.handle_message(update, self.context))

        prompt = answer.await_args.args[0]
        self.assertIn("Место: Лида, Беларусь", prompt)
        self.assertIn("Температура: -2...1°C", prompt)
        self.assertIn("Условия: снег", prompt)
        self.assertIn("Совет", update.message.replies)

    def test_ttl_cache_is_only_cache_and_db_is_read_on_miss(self):
        self.configure_weather()
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))
        reads_after_save = self.bot.db.context_reads
        self.assertEqual(reads_after_save, 1)

        restarted = bh.FishingForecastBot()
        restarted.db = self.bot.db
        restarted._fetch_weather = mock.AsyncMock(return_value=(make_weather(), None))
        restarted.fishing_forecaster.analyze = mock.AsyncMock(return_value="Клев 5/10")

        for _ in range(2):
            self.run_async(restarted.handle_message(make_update(50, "Какой клев?"), self.context))

        self.assertEqual(self.bot.db.context_reads, reads_after_save + 1)
        self.assertIsNotNone(restarted.user_context.get(50))

    def test_start_clears_persisted_context(self):
        self.configure_weather()
        self.run_async(self.bot.handle_message(make_update(50, "Лида"), self.context))
        self.assertIn(50, self.bot.db.context)

        update = make_update(50, "/start")
        self.run_async(self.bot.start_command(update, self.context))

        self.assertNotIn(50, self.bot.db.context)
        self.assertIsNone(self.bot.user_context.get(50))


class IntentRoutingTest(BotTestCase):
    def test_fishing_advice_with_weather_is_answered_by_ai_chat(self):
        self.configure_weather()
        answer = mock.AsyncMock(return_value="Совет по ловле карася")
        with mock.patch.object(bh, 'answer_question', answer):
            update = make_update(50, "Как ловить карася в такую погоду?")
            self.run_async(self.bot.handle_message(update, self.context))

        self.assertTrue(any("Совет по ловле карася" in reply
                            for reply in update.message.replies))
        self.assertFalse(any("Ищу" in reply for reply in update.message.replies))
        self.assertEqual(self.bot.location_resolver.resolve.await_count, 0)
        self.assertEqual(self.bot.weather_service.get_forecast.await_count, 0)

    def test_weather_without_place_uses_saved_context(self):
        self.configure_weather()
        self.bot.db.context[50] = {'last_location': 'Лида', 'last_weather': None}

        update = make_update(50, "Какая погода?")
        self.run_async(self.bot.handle_message(update, self.context))

        self.assertEqual(self.bot.weather_service.get_forecast.await_count, 1)
        self.assertTrue(any("Прогноз погоды" in reply
                            for reply in update.message.replies))

    def test_weather_without_place_and_context_asks_for_city(self):
        self.configure_weather()

        update = make_update(50, "Какая погода завтра?")
        self.run_async(self.bot.handle_message(update, self.context))

        self.assertTrue(any("Напишите название города" in reply
                            for reply in update.message.replies))
        self.assertEqual(self.bot.location_resolver.resolve.await_count, 0)

    def test_weather_with_generic_word_asks_for_city(self):
        self.configure_weather()

        update = make_update(50, "Погода в такую погоду")
        self.run_async(self.bot.handle_message(update, self.context))

        self.assertTrue(any("Напишите название города" in reply
                            for reply in update.message.replies))
        self.assertEqual(self.bot.location_resolver.resolve.await_count, 0)


if __name__ == '__main__':
    unittest.main()

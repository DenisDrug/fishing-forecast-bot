import asyncio
import types
import unittest
from unittest import mock

from tests import stubs  # noqa: F401  (заглушки, если пакеты не установлены)
from tests.test_bot_handlers import FakeBot, FakeDB, make_update

from src import bot_handlers as bh

TABLE_ANSWER = """**Клев окуня в Лиде (20 декабря 2026 г.) – анализ текущих условий**

| Показатель | Значение | Как влияет на окуня |
|----------|----------|----------|
| **Температура воды** | При-поверхностных 3-5 °C в декабре подо льдом температура обычно 2-4 °C. Окунь в это время находится в состоянии покоя, но активен в местах с небольшим притоком тёплой воды (истоки, подводные течения). |
| **Погода** | Пасмурно – стабильный барометрический фронт, без резких перепадов. При облачности клев обычно более равномерный в течение суток. |
| **Давление** | 748 мм рт. ст. – умеренно низкое, типично для циклона. |
"""


class FormatModelAnswerTest(unittest.TestCase):
    def test_bold_and_table_become_readable_blocks(self):
        result = bh._format_model_answer(TABLE_ANSWER)

        self.assertIn('<b>Клев окуня в Лиде (20 декабря 2026 г.) – анализ текущих условий</b>',
                      result)
        self.assertIn('📌 <b>Температура воды</b>', result)
        self.assertIn('• При-поверхностных 3-5 °C', result)
        self.assertIn('📌 <b>Погода</b>', result)
        self.assertIn('📌 <b>Давление</b>', result)
        self.assertNotIn('**', result)
        self.assertNotIn('|', result)
        self.assertNotIn('---', result)
        self.assertNotIn('<b><b>', result)

    def test_table_with_matching_columns_uses_header_labels(self):
        text = "| День | Клев | Совет |\n|---|---|---|\n| Суббота | 5/10 | Утро |"
        result = bh._format_model_answer(text)

        self.assertIn('📌 <b>Суббота</b>', result)
        self.assertIn('• <b>Клев:</b> 5/10', result)
        self.assertIn('• <b>Совет:</b> Утро', result)

    def test_inline_markdown_and_lists(self):
        text = "### Итог\n- **Клев**: *средний*\n1. ~~Мотыль~~\n`червь`\n> Совет\n---"
        result = bh._format_model_answer(text)

        self.assertIn('Итог', result)
        self.assertNotIn('###', result)
        self.assertIn('• <b>Клев</b>: <i>средний</i>', result)
        self.assertIn('1. <s>Мотыль</s>', result)
        self.assertIn('<code>червь</code>', result)
        self.assertIn('💬 Совет', result)
        self.assertIn('──────────', result)

    def test_html_is_escaped_and_links_are_safe(self):
        result = bh._format_model_answer(
            "<script>alert(1)</script> & [ссылка](https://example.com/?a=1&b=2)"
        )

        self.assertNotIn('<script>', result)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; &amp;', result)
        self.assertIn('<a href="https://example.com/?a=1&amp;b=2">ссылка</a>', result)

    def test_plain_text_is_unchanged(self):
        text = "Обычный ответ без разметки.\n\nВторой абзац."
        self.assertEqual(bh._format_model_answer(text), text)

    def test_empty_value(self):
        self.assertEqual(bh._format_model_answer(''), '')


class AnswerFormattingInHandlersTest(unittest.TestCase):
    def setUp(self):
        self.bot = bh.FishingForecastBot()
        self.bot.db = FakeDB()
        self.bot.db.access[50] = {'status': 'approved'}
        self.context = types.SimpleNamespace(bot=FakeBot())

    def run_async(self, coro):
        return asyncio.run(coro)

    def test_ai_chat_answer_is_formatted_for_telegram(self):
        answer = mock.AsyncMock(return_value=TABLE_ANSWER)
        with mock.patch.object(bh, 'answer_question', answer):
            update = make_update(50, "Как ловить щуку?")
            self.run_async(self.bot.handle_message(update, self.context))

        reply = update.message.replies[-1]
        self.assertIn('📌 <b>Температура воды</b>', reply)
        self.assertNotIn('**', reply)
        self.assertNotIn('|', reply)

    def test_fishing_forecast_answer_is_formatted_for_telegram(self):
        weather = {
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
        self.bot._fetch_weather = mock.AsyncMock(return_value=(weather, None))
        self.bot.fishing_forecaster.analyze = mock.AsyncMock(return_value=TABLE_ANSWER)

        update = make_update(50, "Какой клев в Лиде?")
        self.run_async(self.bot.handle_message(update, self.context))

        reply = update.message.replies[-1]
        self.assertIn('🎣 <b>Прогноз клева для Лида, Беларусь</b>', reply)
        self.assertIn('📌 <b>Температура воды</b>', reply)
        self.assertNotIn('**', reply)
        self.assertNotIn('|', reply)


if __name__ == '__main__':
    unittest.main()

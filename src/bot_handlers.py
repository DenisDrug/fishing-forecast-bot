"""Telegram-обработчики бота прогноза клева"""
import html
import logging
import re
from datetime import datetime
from typing import Dict, Optional, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update, User
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
)

from .ai_chat_handler import answer_question
from .config import config
from .database import Database
from .fishing_forecaster import FishingForecaster
from .forecast_utils import slice_forecast
from .http_client import http
from .intent_analyzer import analyze, extract_city_from_query, is_forecast_request
from .location_resolver import LocationResolver
from .utils import TTLCache, split_text, strip_html
from .weather_service import WeatherService

logger = logging.getLogger(__name__)

CONTEXT_TTL_SECONDS = 24 * 3600
INVALID_LOCATION_WORDS = {'на', 'в', 'для', 'по', 'у', 'с', 'за', 'какой', 'какая', 'эти', 'дни'}

WEATHER_QUESTION_PATTERNS = [
    r'клев', r'клюет', r'ловить', r'рыбалк', r'ловится',
    r'на что ловить', r'какая рыба', r'в такую погоду',
    r'при такой температуре', r'завтра.*рыба', r'сегодня.*рыба',
    r'прогноз.*рыб', r'по клеву', r'клев.*будет',
]

WEATHER_EMOJI = [
    (('ясно', 'солн'), '☀️'),
    (('облач',), '☁️'),
    (('дожд', 'лив'), '🌧️'),
    (('снег',), '❄️'),
    (('туман',), '🌫️'),
    (('гроз',), '⛈️'),
]

QUALITY_EMOJI = {
    "Отличный": "🎣🎣🎣🎣🎣",
    "Хороший": "🎣🎣🎣🎣",
    "Средний": "🎣🎣🎣",
    "Слабый": "🎣🎣",
    "Отсутствует": "🎣",
}

HELP_TEXT = (
    "🎣 <b>{name} - Умный рыболовный помощник</b>\n\n"
    "📖 <b>Как работает диалог:</b>\n\n"
    "1️⃣ <b>ШАГ 1: Запрос прогноза</b>\n"
    "Напишите название региона или города\n"
    "<i>Пример:</i> Москва, Санкт-Петербург, Лида\n\n"
    "2️⃣ <b>ШАГ 2: Уточняющие вопросы</b>\n"
    "После получения прогноза можете спросить:\n"
    "• <i>Конкретный водоем:</i> Река Неман, Озеро Белое\n"
    "• <i>Виды рыб:</i> Где ловить щуку? Как поймать окуня?\n"
    "• <i>Насадки и снасти:</i> Какие насадки? Какие снасти использовать?\n"
    "• <i>Места ловли:</i> Где лучше ловить? Какие места?\n\n"
    "🔍 <b>Пример диалога:</b>\n"
    "Вы: Москва\n"
    "Бот: Прогноз для Москвы...\n"
    "Вы: Река Москва\n"
    "Бот: Для реки Москва рекомендую...\n"
    "Вы: Какие насадки для леща?\n"
    "Бот: Для леща используйте...\n\n"
    "📊 <b>Факторы влияния на клев:</b>\n"
    "• <i>Давление:</i> Стабильное (760-763 мм рт.ст.) = хорошо\n"
    "• <i>Температура:</i> 15-25°C = оптимально\n"
    "• <i>Ветер:</i> 1-4 м/с = хорошо\n"
    "• <i>Осадки:</i> Легкий дождь = часто улучшает\n\n"
    "<i>Удачной рыбалки и интересных диалогов!</i> 🎣"
)

QUICK_HELP_TEXT = (
    "🎣 <b>Быстрая помощь:</b>\n\n"
    "📝 <b>Диалоговый режим:</b>\n"
    "1. Запросите прогноз для региона\n"
    "2. Задавайте уточняющие вопросы\n\n"
    "💡 <b>Примеры вопросов:</b>\n"
    "• Река [название] (после прогноза)\n"
    "• Какие насадки для [вид рыбы]?\n"
    "• Где лучше ловить [вид рыбы]?\n"
    "• Какие снасти использовать?\n\n"
    "<i>Попробуйте начать с запроса любого города!</i>"
)

EXAMPLE_TEXT = (
    "🎣 <b>Пример умного диалога:</b>\n\n"
    "👤 <b>Вы:</b> Москва\n"
    "🤖 <b>Бот:</b> Прогноз для Москвы...\n\n"
    "👤 <b>Вы:</b> Река Москва\n"
    "🤖 <b>Бот:</b> Для реки Москва рекомендую...\n\n"
    "👤 <b>Вы:</b> Где ловить щуку?\n"
    "🤖 <b>Бот:</b> Щуку на реке Москва лучше искать...\n\n"
    "👤 <b>Вы:</b> Какие воблеры использовать?\n"
    "🤖 <b>Бот:</b> Для щуки подойдут воблеры...\n\n"
    "<i>Попробуйте такой диалог с ботом!</i> 🎣"
)


def _esc(value) -> str:
    return html.escape(str(value))


def _user_data(user: User) -> Dict:
    return {
        'telegram_id': user.id,
        'username': user.username,
        'first_name': user.first_name,
        'last_name': user.last_name,
    }


def _start_offset(time_period: Optional[str]) -> int:
    if time_period == 'tomorrow':
        return 1
    if time_period == 'day_after_tomorrow':
        return 2
    return 0


def _format_date(day_str: str) -> str:
    try:
        return datetime.strptime(day_str, '%Y-%m-%d').strftime('%d.%m.%Y')
    except ValueError:
        return day_str


def _weather_emoji(description: str) -> str:
    text = description.lower()
    for keywords, emoji in WEATHER_EMOJI:
        if any(keyword in text for keyword in keywords):
            return emoji
    return '🌤️'


def _question_needs_weather(question: str) -> bool:
    text = question.lower()
    return any(re.search(pattern, text) for pattern in WEATHER_QUESTION_PATTERNS)


class FishingForecastBot:
    """Telegram-бот: прогноз погоды и клева, диалоговые уточнения, история запросов"""

    def __init__(self):
        self.db = Database()
        self.location_resolver = LocationResolver()
        self.weather_service = WeatherService()
        self.fishing_forecaster = FishingForecaster()
        self.user_context = TTLCache(maxsize=5000, ttl_seconds=CONTEXT_TTL_SECONDS)

    async def _reply(self, message: Message, html_text: str, **kwargs):
        """Отправляет HTML-текст; длинные тексты делит на части, при ошибке разметки шлет без нее"""
        last = None
        for part in split_text(html_text):
            try:
                last = await message.reply_text(part, parse_mode=ParseMode.HTML, **kwargs)
            except BadRequest as e:
                logger.warning("Telegram не принял HTML-сообщение: %s", e)
                last = await message.reply_text(strip_html(part), **kwargs)
        return last

    @staticmethod
    async def _delete_quietly(message: Optional[Message]):
        if message is None:
            return
        try:
            await message.delete()
        except TelegramError as e:
            logger.debug("Не удалось удалить сообщение: %s", e)

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        self.user_context.pop(user.id)

        self.db.save_user(_user_data(user))
        stats = self.db.get_user_stats(user.id)

        if stats and stats['total_requests'] > 0:
            last_request = stats['last_request'].strftime('%d.%m.%Y %H:%M') if stats['last_request'] else 'Нет'
            welcome = (
                f"🎣 Добро пожаловать обратно, {_esc(user.first_name)}!\n\n"
                f"📊 <b>Ваша статистика:</b>\n"
                f"• Первый запуск: {stats['first_launch'].strftime('%d.%m.%Y')}\n"
                f"• Всего запросов: {stats['total_requests']}\n"
                f"• Последний запрос: {last_request}\n\n"
                f"<b>Новый функционал:</b> Теперь можно задавать уточняющие вопросы!\n"
                f"1. Запросите прогноз для региона\n"
                f"2. Затем спросите про конкретный водоем, насадки или виды рыб\n\n"
                f"Например: <b>Москва</b>, затем <b>Река Москва</b>, затем <b>Какие насадки?</b>"
            )
        else:
            welcome = (
                f"🎣 Привет, {_esc(user.first_name)}!\n\n"
                f"Я — <b>{_esc(config.BOT_NAME)}</b>, твой умный помощник для рыбалки!\n\n"
                f"📈 <b>Что я умею:</b>\n"
                f"• Анализировать погоду на {config.FORECAST_DAYS} дней\n"
                f"• Прогнозировать клев рыбы с помощью ИИ\n"
                f"• Поддерживать диалог - задавайте уточняющие вопросы!\n\n"
                f"🎯 <b>Новый функционал:</b>\n"
                f"1. Запросите прогноз для региона (например: <b>Москва</b>)\n"
                f"2. Затем можете уточнить:\n"
                f"   • Конкретный водоем (река, озеро)\n"
                f"   • Виды рыб\n"
                f"   • Насадки и снасти\n"
                f"   • Места ловли\n\n"
                f"<b>Напишите название города, чтобы начать!</b>"
            )

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 История запросов", callback_data="history")],
            [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
            [InlineKeyboardButton("🎣 Пример диалога", callback_data="example_dialog")],
        ])
        await self._reply(update.message, welcome, reply_markup=keyboard)

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self._reply(update.message, HELP_TEXT.format(name=_esc(config.BOT_NAME)))

    async def history_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self._reply(update.message, self._history_text(update.effective_user.id))

    def _history_text(self, telegram_id: int) -> str:
        rows = self.db.get_history(telegram_id, limit=10)
        if not rows:
            return ("📭 У вас еще нет истории запросов.\n"
                    "Напишите название региона, чтобы получить первый прогноз!")

        lines = ["📚 <b>История ваших запросов:</b>", ""]
        for index, row in enumerate(rows, 1):
            emoji = QUALITY_EMOJI.get(row['quality'], "🎣")
            lines += [
                f"{index}. <b>{_esc(row['region'])}</b>",
                f"   📅 {row['date']:%d.%m.%Y %H:%M}",
                f"   {emoji} {_esc(row['quality'] or 'Не оценено')}",
                f"   🆔 #{row['id']}",
                "",
            ]
        lines += [
            f"📊 <b>Всего запросов:</b> {len(rows)}",
            f"👤 <b>ID пользователя:</b> {telegram_id}",
            "",
            "<i>Чтобы повторить запрос, просто напишите название региона</i>",
        ]
        return "\n".join(lines)

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.message
        text = message.text.strip()
        analysis = analyze(text)
        intent = analysis['intent']

        if intent == 'fishing_forecast' and (analysis['location'] or is_forecast_request(text)):
            await self._handle_fishing_request(update, analysis)
        elif analysis['location'] and intent == 'weather':
            await self._handle_weather_request(update, analysis)
        elif '?' in text or intent in ('general_question', 'fishing_forecast'):
            await self._handle_ai_chat(update, text, analysis)
        else:
            await self._reply(message, "🎣 Напишите название города для прогноза или задайте вопрос о рыбалке.")

    async def _handle_ai_chat(self, update: Update, question: str, analysis: Dict):
        message = update.message
        user_id = update.effective_user.id

        thinking = await message.reply_text("🤔 Думаю над ответом...")
        prompt = question
        last_weather = (self.user_context.get(user_id) or {}).get('last_weather')

        if last_weather and _question_needs_weather(question):
            prompt += (
                "\n\nКОНТЕКСТ ПОГОДЫ (последний запрос пользователя):\n"
                f"Место: {last_weather['location']}\n"
                f"Температура: {last_weather['temp_min']}...{last_weather['temp_max']}°C\n"
                f"Условия: {last_weather['conditions']}\n"
                f"Давление: {last_weather['pressure']} мм рт.ст.\n"
                f"Ветер: {last_weather['wind_speed']} м/с\n"
                f"Дата: {last_weather['date']}\n"
            )
        elif analysis['location']:
            prompt += f" [Место: {analysis['location']}]"

        answer = await answer_question(prompt)
        await self._delete_quietly(thinking)
        await self._reply(message, _esc(answer))
        await self._save_history(update.effective_user, question, answer)

    async def _handle_weather_request(self, update: Update, analysis: Dict):
        message = update.message
        user_id = update.effective_user.id

        location = analysis['location']
        if location and location.lower() in INVALID_LOCATION_WORDS:
            location = extract_city_from_query(message.text)

        if not location or len(location) < 2:
            await self._reply(message, "❌ Не удалось определить город. "
                                       "Укажите название явно, например: 'Лида' или 'Погода в Лиде'")
            return

        await self._reply(message, f"🌤️ Ищу '{_esc(location)}'...")

        weather, error = await self._fetch_weather(
            location, _start_offset(analysis['time_period']), analysis['days']
        )
        if error:
            await self._reply(message, error)
            return

        self._remember_weather(user_id, weather)
        await self._reply(message, self._format_weather(weather))

    async def _handle_fishing_request(self, update: Update, analysis: Dict):
        message = update.message
        user = update.effective_user
        query = message.text.strip()
        context_data = self.user_context.get(user.id) or {}

        location = analysis['location'] or context_data.get('last_location')
        if not location:
            await self._reply(message, "Для прогноза клева укажите место. Например: "
                                       "'Какой клев в Лиде?' или 'Будет ли рыба клевать завтра в Москве?'")
            return

        thinking = await message.reply_text(f"🎣 Анализирую условия для рыбалки в {location}...")
        try:
            weather, error = await self._fetch_weather(
                location, _start_offset(analysis['time_period']), analysis['days']
            )
            if error:
                await self._reply(message, error)
                return

            self._remember_weather(user.id, weather)
            analysis_text = await self.fishing_forecaster.analyze(weather, query)
        finally:
            await self._delete_quietly(thinking)

        response = f"🎣 <b>Прогноз клева для {_esc(weather['location'])}</b>\n\n{_esc(analysis_text)}"
        await self._reply(message, response)
        await self._save_history(user, weather['location'], analysis_text)

    async def _fetch_weather(self, location: str, start_offset: int,
                             days: int) -> Tuple[Optional[Dict], Optional[str]]:
        """Прогноз для места: возвращает (погода, None) или (None, текст ошибки в HTML)"""
        resolved = await self.location_resolver.resolve(location)
        if not resolved:
            return None, f"❌ Не удалось найти '{_esc(location)}'. Проверьте название места."

        forecast = await self.weather_service.get_forecast(
            resolved['lat'], resolved['lon'], resolved['local_name']
        )
        if not forecast:
            return None, f"❌ Не удалось получить данные для '{_esc(location)}'."

        picked = slice_forecast(forecast['forecast'], start_offset, days)
        if not picked:
            return None, f"❌ Не удалось подобрать прогноз по дате для '{_esc(location)}'."

        return {
            'name': resolved['local_name'],
            'location': forecast['location'],
            'forecast': picked,
        }, None

    def _remember_weather(self, user_id: int, weather: Dict):
        """Сохраняет место и первый день прогноза для уточняющих вопросов"""
        first = weather['forecast'][0]
        context_data = self.user_context.get(user_id) or {}
        context_data['last_location'] = weather['name']
        context_data['last_weather'] = {
            'location': weather['location'],
            'temp_min': first['temp_min'],
            'temp_max': first['temp_max'],
            'conditions': first['weather'],
            'pressure': first['pressure'],
            'wind_speed': first['wind_speed'],
            'date': first['date'],
        }
        self.user_context.set(user_id, context_data)

    @staticmethod
    def _format_weather(weather: Dict) -> str:
        lines = [f"🌤️ <b>Прогноз погоды для {_esc(weather['location'])}</b>", ""]
        for day in weather['forecast']:
            lines += [
                f"📅 <b>{_format_date(day['date'])}</b> {_weather_emoji(day['weather'])}",
                f"• {_esc(day['weather'].capitalize())}",
                f"• Температура: {day['temp_min']}°C...{day['temp_max']}°C",
                f"• Давление: {day['pressure']} мм рт.ст.",
                f"• Влажность: {day['humidity']}%",
                f"• Ветер: {day['wind_speed']} м/с",
            ]
            if day['precipitation'] > 0:
                lines.append(f"• Осадки: {day['precipitation']} мм")
            lines.append("")
        return "\n".join(lines).rstrip()

    async def _save_history(self, user: User, region: str, response: str):
        try:
            user_db_id = self.db.save_user(_user_data(user))
            self.db.save_forecast_request(user_db_id, region, response)
        except Exception:
            logger.exception("Не удалось сохранить запрос в историю")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        if query.data == "history":
            text = self._history_text(query.from_user.id)
        elif query.data == "help":
            text = QUICK_HELP_TEXT
        elif query.data == "example_dialog":
            text = EXAMPLE_TEXT
        else:
            return

        await query.edit_message_text(text, parse_mode=ParseMode.HTML)

    async def error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE):
        logger.error("Ошибка в обработчике бота", exc_info=context.error)

        if not isinstance(update, Update) or update.effective_chat is None:
            return
        try:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text="❌ Произошла непредвиденная ошибка. Попробуйте еще раз или обратитесь к разработчику.",
            )
        except TelegramError as e:
            logger.error("Не удалось отправить сообщение об ошибке: %s", e)

    def setup_handlers(self, application: Application):
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("history", self.history_command))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        application.add_handler(CallbackQueryHandler(self.handle_callback))
        application.add_error_handler(self.error_handler)

    async def _shutdown(self, application: Application):
        await http.close()
        self.db.close()

    def run(self):
        """Запуск бота; ошибки конфигурации и БД пробрасываются наружу с ненулевым кодом выхода"""
        config.validate()
        self.db.init_tables()

        self.application = (
            Application.builder()
            .token(config.TELEGRAM_BOT_TOKEN)
            .post_shutdown(self._shutdown)
            .build()
        )
        self.setup_handlers(self.application)
        logger.info("Запускаю бота: %s", config.BOT_NAME)
        self.application.run_polling(allowed_updates=Update.ALL_TYPES)

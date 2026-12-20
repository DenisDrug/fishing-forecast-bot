"""Telegram-обработчики бота прогноза клева"""
import asyncio
import html
import logging
import math
import re
from datetime import datetime
from typing import Dict, Optional, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update, User
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters
)

from .access import (
    APPROVED, CALLBACK_PREFIX, PENDING, REJECTED, STATUS_ICONS, STATUS_TITLES, callback, display_name,
    parse_callback,
)
from .access_service import AccessService
from .presentation import start_welcome
from . import admin_views
from .ai_chat_handler import answer_question
from .config import config
from .context_service import UserContextService
from .database import Database
from .fishing_forecaster import FishingForecaster
from .http_client import http
from .history_service import HistoryService
from .intent_analyzer import analyze
from .location_resolver import LocationResolver
from .rate_limit import (
    GROQ_REQUESTS_PER_MINUTE,
    MAX_MESSAGE_LENGTH,
    OPENWEATHER_REQUESTS_PER_MINUTE,
    RATE_LIMIT_WINDOW_SECONDS,
    PerUserRateLimiter,
    rate_limit_message,
)
from .request_router import route_request
from .scenarios.ai_chat import handle_ai_chat
from .scenarios.fishing_forecast import handle_fishing_request
from .scenarios.weather import handle_weather_request
from .utils import TTLCache, split_text, strip_html
from .weather_service import WeatherService
from .weather_forecast_service import WeatherForecastService
from .telegram_wiring import register_handlers

logger = logging.getLogger(__name__)

CONTEXT_TTL_SECONDS = 24 * 3600
ACCESS_NOTICE_TTL_SECONDS = 300
TOO_LONG_MESSAGE = (
    f"❌ Сообщение слишком длинное: максимум {MAX_MESSAGE_LENGTH} символов. "
    "Сократите текст и попробуйте снова."
)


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


from .presentation import (
    _format_model_answer,
    format_date as _format_date,
    weather_emoji as _weather_emoji,
    format_weather as _format_weather_impl,
)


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


class FishingForecastBot:
    """Telegram-бот: прогноз погоды и клева, диалоговые уточнения, история запросов"""

    def __init__(self):
        self.db = Database()
        self.access_service = AccessService(lambda: self.db)
        self.location_resolver = LocationResolver()
        self.weather_service = WeatherService()
        self.fishing_forecaster = FishingForecaster()
        self.user_context = TTLCache(maxsize=5000, ttl_seconds=CONTEXT_TTL_SECONDS)
        self.context_service = UserContextService(lambda: self.db, self.user_context)
        self.history_service = HistoryService(lambda: self.db)
        self.access_notices = TTLCache(maxsize=5000, ttl_seconds=ACCESS_NOTICE_TTL_SECONDS)
        self.weather_limiter = PerUserRateLimiter(
            OPENWEATHER_REQUESTS_PER_MINUTE, RATE_LIMIT_WINDOW_SECONDS
        )
        self.weather_forecast_service = WeatherForecastService(
            self.location_resolver, self.weather_service, self.weather_limiter
        )
        self.groq_limiter = PerUserRateLimiter(GROQ_REQUESTS_PER_MINUTE, RATE_LIMIT_WINDOW_SECONDS)

    async def _get_context(self, user_id: int) -> Dict:
        """Контекст пользователя: из TTLCache, а при промахе — из PostgreSQL"""
        return await self.context_service.get(user_id)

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

    def _is_admin(self, telegram_id: int) -> bool:
        return telegram_id == config.ADMIN_TELEGRAM_ID

    async def _send_html(self, context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str,
                         reply_markup=None) -> bool:
        try:
            await context.bot.send_message(chat_id=chat_id, text=text, parse_mode=ParseMode.HTML,
                                           reply_markup=reply_markup)
            return True
        except TelegramError as e:
            logger.warning("Не удалось отправить сообщение %s: %s", chat_id, e)
            return False

    async def _ensure_access(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
        """Пропускает одобренных пользователей; остальным отвечает статусом и отправляет запрос админу"""
        user = update.effective_user
        if self._is_admin(user.id):
            return True

        status = await self.access_service.get_status(user.id)
        if status == APPROVED:
            return True

        if status is None:
            if await self.access_service.request_access(_user_data(user)):
                await self._notify_admin_about_request(context, user)
            text = ("⏳ Запрос на доступ отправлен администратору.\n"
                    "Ждите, пока вас одобрят.")
        elif status == PENDING:
            text = "⏳ Ваш запрос еще на рассмотрении. Ждите, пока вас одобрят."
        else:
            text = "⛔ Администратор отказал в доступе к боту."

        # Не отвечаем на каждое сообщение: иначе ждущий пользователь может засыпать чат
        if self.access_notices.get(user.id) is None:
            self.access_notices.set(user.id, True)
            await self._send_html(context, update.effective_chat.id, text)
        return False

    async def _notify_admin_about_request(self, context: ContextTypes.DEFAULT_TYPE, user: User):
        username = f" @{_esc(user.username)}" if user.username else ""
        text = (
            "🔔 <b>Запрос на доступ к боту</b>\n\n"
            f"👤 {_esc(user.full_name)}{username}\n"
            f"🆔 <code>{user.id}</code>"
        )
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Добавить", callback_data=callback('approve', user.id)),
            InlineKeyboardButton("❌ Отказать", callback_data=callback('reject', user.id)),
        ]])
        if not await self._send_html(context, config.ADMIN_TELEGRAM_ID, text, keyboard):
            logger.error(
                "Администратор %s не получил запрос на доступ от %s. "
                "Откройте бота под админ-аккаунтом и нажмите /start.",
                config.ADMIN_TELEGRAM_ID, user.id,
            )

    async def _menu_view(self) -> Tuple[str, InlineKeyboardMarkup]:
        rows = await asyncio.to_thread(self.db.list_access, 1000)
        return admin_views.menu_view(
            rows, statuses={'pending': PENDING, 'approved': APPROVED, 'rejected': REJECTED},
            titles=STATUS_TITLES, callback=callback,
        )

    async def _list_view(self) -> Tuple[str, InlineKeyboardMarkup]:
        rows = await asyncio.to_thread(self.db.list_access, 50)
        return admin_views.list_view(rows, icons=STATUS_ICONS, display_name=display_name,
                                     callback=callback)

    def _card_view(self, row: Dict) -> Tuple[str, InlineKeyboardMarkup]:
        return admin_views.card_view(
            row, titles=STATUS_TITLES,
            statuses={'pending': PENDING, 'approved': APPROVED, 'rejected': REJECTED},
            callback=callback, display_name=display_name, escape=_esc,
        )

    def _confirm_delete_view(self, row: Dict) -> Tuple[str, InlineKeyboardMarkup]:
        return admin_views.confirm_delete_view(
            row, callback=callback, display_name=display_name, escape=_esc,
        )

    async def users_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            return
        text, keyboard = await self._menu_view()
        await self._reply(update.message, text, reply_markup=keyboard)

    async def _show_admin_view(self, query, text: str, keyboard: InlineKeyboardMarkup):
        try:
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
        except BadRequest as e:
            logger.debug("Меню администратора не обновлено: %s", e)

    async def _handle_access_callback(self, query, context: ContextTypes.DEFAULT_TYPE, data: str):
        admin_id = query.from_user.id
        if not self._is_admin(admin_id):
            await query.answer("Недостаточно прав", show_alert=True)
            return

        parsed = parse_callback(data)
        if parsed is None:
            await query.answer()
            return

        action, telegram_id = parsed
        if action == 'menu':
            await query.answer()
            await self._show_admin_view(query, *await self._menu_view())
            return
        if action == 'list':
            await query.answer()
            await self._show_admin_view(query, *await self._list_view())
            return

        row = await self.access_service.get(telegram_id)
        if row is None:
            await query.answer("Пользователь не найден", show_alert=True)
            return

        if action == 'user':
            await query.answer()
            await self._show_admin_view(query, *self._card_view(row))
            return
        if action == 'ask_delete':
            await query.answer()
            await self._show_admin_view(query, *self._confirm_delete_view(row))
            return

        if action == 'delete':
            await self.access_service.delete(telegram_id)
            notice = ("⛔ Ваш доступ к боту отключен администратором.\n"
                      "Чтобы снова получить доступ, напишите боту.")
            await query.answer("Пользователь удален")
            await self._send_html(context, telegram_id, notice)
            await self._show_admin_view(query, *await self._list_view())
            return

        new_status = APPROVED if action == 'approve' else REJECTED
        await self.access_service.set_status(telegram_id, new_status, admin_id)
        if new_status == APPROVED:
            notice = "✅ Администратор одобрил доступ. Можно пользоваться ботом: напишите город или вопрос."
            toast = "Пользователь одобрен"
        else:
            notice = "⛔ Администратор отказал в доступе к боту."
            toast = "Пользователю отказано"

        await query.answer(toast)
        await self._send_html(context, telegram_id, notice)
        row = await self.access_service.get(telegram_id)
        await self._show_admin_view(query, *self._card_view(row))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._ensure_access(update, context):
            return
        user = update.effective_user
        self.user_context.pop(user.id)
        try:
            await asyncio.to_thread(self.db.clear_user_context, user.id)
        except Exception:
            logger.exception("Не удалось очистить контекст пользователя в PostgreSQL")

        await asyncio.to_thread(self.db.save_user, _user_data(user))
        stats = await asyncio.to_thread(self.db.get_user_stats, user.id)

        welcome, keyboard = start_welcome(
            user.first_name, config.BOT_NAME, config.FORECAST_DAYS, stats
        )
        await self._reply(update.message, welcome, reply_markup=keyboard)

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._ensure_access(update, context):
            return
        await self._reply(update.message, HELP_TEXT.format(name=_esc(config.BOT_NAME)))

    async def history_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._ensure_access(update, context):
            return
        await self._reply(update.message, await self._history_text(update.effective_user.id))

    async def _history_text(self, telegram_id: int) -> str:
        return await self.history_service.render(telegram_id, QUALITY_EMOJI, _esc)

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._ensure_access(update, context):
            return
        message = update.message
        raw_text = message.text or ''
        if len(raw_text) > MAX_MESSAGE_LENGTH:
            await self._reply(message, TOO_LONG_MESSAGE)
            return
        text = raw_text.strip()
        analysis = analyze(text)
        route = route_request(text, analysis)
        if route == 'fishing_forecast':
            await self._handle_fishing_request(update, analysis)
        elif route == 'weather':
            await self._handle_weather_request(update, analysis)
        elif route == 'ai_chat':
            await self._handle_ai_chat(update, text, analysis)
        else:
            await self._reply(message, "🎣 Напишите название города для прогноза или задайте вопрос о рыбалке.")

    async def _handle_ai_chat(self, update: Update, question: str, analysis: Dict):
        await handle_ai_chat(
            update,
            question,
            analysis,
            hit_groq_limit=self.groq_limiter.hit,
            get_context=self._get_context,
            answer_question=answer_question,
            reply=self._reply,
            delete_quietly=self._delete_quietly,
            save_history=self._save_history,
            rate_limit_message=rate_limit_message,
            format_answer=_format_model_answer,
            groq_limit=GROQ_REQUESTS_PER_MINUTE,
        )

    async def _handle_weather_request(self, update: Update, analysis: Dict):
        await handle_weather_request(
            update,
            analysis,
            reply=self._reply,
            get_context=self._get_context,
            fetch_weather=self._fetch_weather,
            remember_weather=self._remember_weather,
            format_weather=self._format_weather,
        )

    async def _handle_fishing_request(self, update: Update, analysis: Dict):
        await handle_fishing_request(
            update,
            analysis,
            get_context=self._get_context,
            hit_groq_limit=self.groq_limiter.hit,
            reply=self._reply,
            fetch_weather=self._fetch_weather,
            remember_weather=self._remember_weather,
            analyze_fishing=self.fishing_forecaster.analyze,
            delete_quietly=self._delete_quietly,
            save_history=self._save_history,
            make_rate_limit_message=rate_limit_message,
            format_model_answer=_format_model_answer,
            escape=_esc,
            start_offset=_start_offset,
            groq_limit=GROQ_REQUESTS_PER_MINUTE,
        )

    async def _fetch_weather(self, location: str, start_offset: int,
                             days: int, user_id: int) -> Tuple[Optional[Dict], Optional[str]]:
        """Прогноз для места: возвращает (погода, None) или (None, текст ошибки в HTML)"""
        return await self.weather_forecast_service.fetch(
            location, start_offset, days, user_id
        )

    async def _remember_weather(self, user_id: int, weather: Dict):
        """Сохраняет место и первый день прогноза в PostgreSQL и в TTLCache как кэш"""
        await self.context_service.save_weather(user_id, weather)

    @staticmethod
    def _format_weather(weather: Dict) -> str:
        return _format_weather_impl(weather)

    async def _save_history(self, user: User, region: str, response: str):
        await self.history_service.save(user, region, response)

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        if (query.data or '').startswith(CALLBACK_PREFIX):
            await self._handle_access_callback(query, context, query.data)
            return

        if not await self._ensure_access(update, context):
            await query.answer()
            return
        await query.answer()

        if query.data == "history":
            text = await self._history_text(query.from_user.id)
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
        register_handlers(application, self)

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

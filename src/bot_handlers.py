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
from .ai_chat_handler import answer_question
from .config import config
from .database import Database
from .fishing_forecaster import FishingForecaster
from .forecast_utils import slice_forecast
from .http_client import http
from .intent_analyzer import analyze, extract_city_from_query, is_forecast_request
from .location_resolver import LocationResolver
from .rate_limit import PerUserRateLimiter
from .utils import TTLCache, split_text, strip_html
from .weather_service import WeatherService

logger = logging.getLogger(__name__)

CONTEXT_TTL_SECONDS = 24 * 3600
ACCESS_NOTICE_TTL_SECONDS = 300
MAX_MESSAGE_LENGTH = 2000
RATE_LIMIT_WINDOW_SECONDS = 60
OPENWEATHER_REQUESTS_PER_MINUTE = 10
GROQ_REQUESTS_PER_MINUTE = 5
INVALID_LOCATION_WORDS = {'на', 'в', 'для', 'по', 'у', 'с', 'за', 'какой', 'какая', 'эти', 'дни'}

TOO_LONG_MESSAGE = (
    f"❌ Сообщение слишком длинное: максимум {MAX_MESSAGE_LENGTH} символов. "
    "Сократите текст и попробуйте снова."
)


def _rate_limit_message(limit: int, what: str, wait_seconds: float) -> str:
    seconds = max(1, math.ceil(wait_seconds))
    return (f"⏳ Слишком много запросов {what}: не более {limit} в минуту. "
            f"Попробуйте снова через {seconds} сек.")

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


_TABLE_SEPARATOR_RE = re.compile(r'^:?-{2,}:?$')
_MARKDOWN_LINK_RE = re.compile(r'\[([^\]]+)\]\((https?://[^\s)]+)\)')


def _format_inline_markdown(text: str) -> str:
    """Escape text for Telegram HTML and convert simple inline Markdown."""
    text = html.escape(text, quote=True)
    text = re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'__(.+?)__', r'<b>\1</b>', text)
    text = re.sub(r'~~(.+?)~~', r'<s>\1</s>', text)
    text = re.sub(r'(?<!\*)\*(?!\*)([^*\n]+?)(?<!\*)\*(?!\*)', r'<i>\1</i>', text)
    text = re.sub(r'`([^`\n]+)`', r'<code>\1</code>', text)
    text = _MARKDOWN_LINK_RE.sub(r'<a href="\2">\1</a>', text)
    return text


def _is_table_line(line: str) -> bool:
    stripped = line.strip()
    if '|' not in stripped:
        return False
    return (stripped.startswith('|') or stripped.endswith('|')
            or stripped.count('|') >= 2)


def _split_table_row(line: str):
    stripped = line.strip()
    if stripped.startswith('|'):
        stripped = stripped[1:]
    if stripped.endswith('|'):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split('|')]


def _format_model_answer(value: str) -> str:
    """Convert Markdown from the model into readable Telegram HTML."""
    text = str(value or '').strip()
    lines = text.splitlines()
    formatted = []
    table_rows = []

    def flush_table():
        if not table_rows:
            return
        rows = []
        headers = None
        for cells in table_rows:
            if cells and all(_TABLE_SEPARATOR_RE.match(cell) for cell in cells if cell):
                continue
            if headers is None:
                headers = cells
            else:
                rows.append(cells)
        table_rows.clear()

        if formatted and formatted[-1] != '':
            formatted.append('')
        if not rows:
            formatted.extend('• ' + _format_inline_markdown(cell) for cell in headers if cell)
            return

        blocks = []
        for cells in rows:
            cells = [cell for cell in cells]
            if not any(cells):
                continue
            first, rest = cells[0], cells[1:]
            block = []
            if first:
                first_html = re.sub(r'</?b>', '', _format_inline_markdown(first))
                block.append('📌 <b>' + first_html + '</b>')
            if len(cells) == len(headers) and len(headers) > 1:
                for index, cell in enumerate(rest, start=1):
                    if not cell:
                        continue
                    title = ''
                    if headers[index]:
                        title = re.sub(r'</?b>', '',
                                       _format_inline_markdown(headers[index]))
                    prefix = f'<b>{title}:</b> ' if title else ''
                    block.append(f'• {prefix}{_format_inline_markdown(cell)}')
            else:
                block.extend('• ' + _format_inline_markdown(cell) for cell in rest if cell)
            if not block:
                block.append('• ' + _format_inline_markdown(first))
            blocks.append('\n'.join(block))
        formatted.append('\n\n'.join(blocks))
        formatted.append('')

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_table()
            formatted.append('')
            continue
        if _is_table_line(line):
            table_rows.append(_split_table_row(line))
            continue
        flush_table()
        if re.fullmatch(r'[-*_]{3,}', stripped.replace(' ', '')):
            formatted.append('──────────')
            continue
        stripped = re.sub(r'^#{1,6}\s*', '', stripped)
        if stripped.startswith('>'):
            stripped = '💬 ' + stripped.lstrip('>').strip()
        stripped = re.sub(r'^[-*+]\s+', '• ', stripped)
        formatted.append(_format_inline_markdown(stripped))
    flush_table()

    result = '\n'.join(formatted).strip()
    return re.sub(r'\n{3,}', '\n\n', result)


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
        self.access_notices = TTLCache(maxsize=5000, ttl_seconds=ACCESS_NOTICE_TTL_SECONDS)
        self.weather_limiter = PerUserRateLimiter(
            OPENWEATHER_REQUESTS_PER_MINUTE, RATE_LIMIT_WINDOW_SECONDS
        )
        self.groq_limiter = PerUserRateLimiter(GROQ_REQUESTS_PER_MINUTE, RATE_LIMIT_WINDOW_SECONDS)

    async def _get_context(self, user_id: int) -> Dict:
        """Контекст пользователя: из TTLCache, а при промахе — из PostgreSQL"""
        cached = self.user_context.get(user_id)
        if cached is not None:
            return dict(cached)

        try:
            stored = await asyncio.to_thread(self.db.get_user_context, user_id)
        except Exception:
            logger.exception("Не удалось прочитать контекст пользователя из PostgreSQL")
            return {}
        if not stored:
            return {}

        self.user_context.set(user_id, dict(stored))
        return stored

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

        status = await asyncio.to_thread(self.db.get_access_status, user.id)
        if status == APPROVED:
            return True

        if status is None:
            if await asyncio.to_thread(self.db.create_access_request, _user_data(user)):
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
        counts = {status: sum(1 for row in rows if row['status'] == status) for status in STATUS_TITLES}
        text = (
            "👥 <b>Управление доступом</b>\n\n"
            f"⏳ Ждут одобрения: {counts[PENDING]}\n"
            f"✅ С доступом: {counts[APPROVED]}\n"
            f"⛔ Отказано: {counts[REJECTED]}"
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📋 Список пользователей", callback_data=callback('list'))],
        ])
        return text, keyboard

    async def _list_view(self) -> Tuple[str, InlineKeyboardMarkup]:
        rows = await asyncio.to_thread(self.db.list_access, 50)
        if not rows:
            text = "📋 Пользователей с запросами пока нет."
        else:
            text = f"📋 <b>Пользователи ({len(rows)})</b>\nНажмите на пользователя, чтобы открыть карточку."

        keyboard = [
            [InlineKeyboardButton(
                f"{STATUS_ICONS[row['status']]} {display_name(row)}"[:60],
                callback_data=callback('user', row['telegram_id']),
            )]
            for row in rows
        ]
        keyboard.append([InlineKeyboardButton("⬅️ В меню", callback_data=callback('menu'))])
        return text, InlineKeyboardMarkup(keyboard)

    def _card_view(self, row: Dict) -> Tuple[str, InlineKeyboardMarkup]:
        telegram_id = row['telegram_id']
        status = row['status']
        text = (
            f"👤 <b>{_esc(display_name(row))}</b>\n"
            f"🆔 <code>{telegram_id}</code>\n"
            f"Статус: {STATUS_TITLES[status]}\n"
            f"Запрос: {row['requested_at']:%d.%m.%Y %H:%M}"
        )

        actions = {
            PENDING: [('approve', "✅ Одобрить"), ('reject', "❌ Отказать")],
            APPROVED: [('reject', "⛔ Отказать")],
            REJECTED: [('approve', "✅ Одобрить")],
        }[status]
        buttons = [InlineKeyboardButton(label, callback_data=callback(action, telegram_id))
                   for action, label in actions]
        keyboard = [buttons, [InlineKeyboardButton("🗑 Удалить", callback_data=callback('ask_delete', telegram_id))],
                    [InlineKeyboardButton("⬅️ К списку", callback_data=callback('list'))]]
        return text, InlineKeyboardMarkup(keyboard)

    def _confirm_delete_view(self, row: Dict) -> Tuple[str, InlineKeyboardMarkup]:
        text = (
            f"🗑 Удалить пользователя <b>{_esc(display_name(row))}</b>?\n\n"
            "Доступ к боту будет снят. Профиль и история запросов сохранятся."
        )
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("⚠️ Да, удалить", callback_data=callback('delete', row['telegram_id']))],
            [InlineKeyboardButton("Отмена", callback_data=callback('user', row['telegram_id']))],
        ])
        return text, keyboard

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

        row = await asyncio.to_thread(self.db.get_access, telegram_id)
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
            await asyncio.to_thread(self.db.delete_access, telegram_id)
            notice = ("⛔ Ваш доступ к боту отключен администратором.\n"
                      "Чтобы снова получить доступ, напишите боту.")
            await query.answer("Пользователь удален")
            await self._send_html(context, telegram_id, notice)
            await self._show_admin_view(query, *await self._list_view())
            return

        new_status = APPROVED if action == 'approve' else REJECTED
        await asyncio.to_thread(self.db.set_access_status, telegram_id, new_status, admin_id)
        if new_status == APPROVED:
            notice = "✅ Администратор одобрил доступ. Можно пользоваться ботом: напишите город или вопрос."
            toast = "Пользователь одобрен"
        else:
            notice = "⛔ Администратор отказал в доступе к боту."
            toast = "Пользователю отказано"

        await query.answer(toast)
        await self._send_html(context, telegram_id, notice)
        row = await asyncio.to_thread(self.db.get_access, telegram_id)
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
        if not await self._ensure_access(update, context):
            return
        await self._reply(update.message, HELP_TEXT.format(name=_esc(config.BOT_NAME)))

    async def history_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await self._ensure_access(update, context):
            return
        await self._reply(update.message, await self._history_text(update.effective_user.id))

    async def _history_text(self, telegram_id: int) -> str:
        rows = await asyncio.to_thread(self.db.get_history, telegram_id, 10)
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
        if not await self._ensure_access(update, context):
            return
        message = update.message
        raw_text = message.text or ''
        if len(raw_text) > MAX_MESSAGE_LENGTH:
            await self._reply(message, TOO_LONG_MESSAGE)
            return
        text = raw_text.strip()
        analysis = analyze(text)
        intent = analysis['intent']

        if intent == 'fishing_forecast' and (analysis['location'] or is_forecast_request(text)):
            await self._handle_fishing_request(update, analysis)
        elif intent == 'weather':
            await self._handle_weather_request(update, analysis)
        elif '?' in text or intent in ('general_question', 'fishing_forecast'):
            await self._handle_ai_chat(update, text, analysis)
        else:
            await self._reply(message, "🎣 Напишите название города для прогноза или задайте вопрос о рыбалке.")

    async def _handle_ai_chat(self, update: Update, question: str, analysis: Dict):
        message = update.message
        user_id = update.effective_user.id

        wait = self.groq_limiter.hit(user_id)
        if wait is not None:
            await self._reply(
                message, _rate_limit_message(GROQ_REQUESTS_PER_MINUTE, "к ИИ", wait)
            )
            return

        thinking = await message.reply_text("🤔 Думаю над ответом...")
        prompt = question
        context_data = await self._get_context(user_id)
        last_weather = context_data.get('last_weather')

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
        await self._reply(message, _format_model_answer(answer))
        await self._save_history(update.effective_user, question, answer)

    async def _handle_weather_request(self, update: Update, analysis: Dict):
        message = update.message
        user_id = update.effective_user.id

        location = analysis['location']
        if location and location.lower() in INVALID_LOCATION_WORDS:
            location = extract_city_from_query(message.text)

        if not location:
            context_data = await self._get_context(user_id)
            location = context_data.get('last_location')

        if not location or len(location) < 2:
            await self._reply(message, "🎣 Напишите название города для прогноза погоды. "
                                       "Укажите название явно, например: 'Лида' или 'Погода в Лиде'")
            return

        await self._reply(message, f"🌤️ Ищу '{_esc(location)}'...")

        weather, error = await self._fetch_weather(
            location, _start_offset(analysis['time_period']), analysis['days'], user_id
        )
        if error:
            await self._reply(message, error)
            return

        await self._remember_weather(user_id, weather)
        await self._reply(message, self._format_weather(weather))

    async def _handle_fishing_request(self, update: Update, analysis: Dict):
        message = update.message
        user = update.effective_user
        query = message.text.strip()
        context_data = await self._get_context(user.id)

        location = analysis['location'] or context_data.get('last_location')
        if not location:
            await self._reply(message, "Для прогноза клева укажите место. Например: "
                                       "'Какой клев в Лиде?' или 'Будет ли рыба клевать завтра в Москве?'")
            return

        wait = self.groq_limiter.hit(user.id)
        if wait is not None:
            await self._reply(
                message, _rate_limit_message(GROQ_REQUESTS_PER_MINUTE, "к ИИ", wait)
            )
            return

        thinking = await message.reply_text(f"🎣 Анализирую условия для рыбалки в {location}...")
        try:
            weather, error = await self._fetch_weather(
                location, _start_offset(analysis['time_period']), analysis['days'], user.id
            )
            if error:
                await self._reply(message, error)
                return

            await self._remember_weather(user.id, weather)
            analysis_text = await self.fishing_forecaster.analyze(weather, query)
        finally:
            await self._delete_quietly(thinking)

        response = (f"🎣 <b>Прогноз клева для {_esc(weather['location'])}</b>\n\n"
                    f"{_format_model_answer(analysis_text)}")
        await self._reply(message, response)
        await self._save_history(user, weather['location'], analysis_text)

    async def _fetch_weather(self, location: str, start_offset: int,
                             days: int, user_id: int) -> Tuple[Optional[Dict], Optional[str]]:
        """Прогноз для места: возвращает (погода, None) или (None, текст ошибки в HTML)"""
        wait = self.weather_limiter.hit(user_id)
        if wait is not None:
            return None, _rate_limit_message(
                OPENWEATHER_REQUESTS_PER_MINUTE, "прогноза погоды", wait
            )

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

    async def _remember_weather(self, user_id: int, weather: Dict):
        """Сохраняет место и первый день прогноза в PostgreSQL и в TTLCache как кэш"""
        first = weather['forecast'][0]
        context_data = await self._get_context(user_id)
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
        try:
            await asyncio.to_thread(
                self.db.save_user_context, user_id,
                context_data['last_location'], context_data['last_weather'],
            )
        except Exception:
            logger.exception("Не удалось сохранить контекст пользователя в PostgreSQL")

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
            user_db_id = await asyncio.to_thread(self.db.save_user, _user_data(user))
            await asyncio.to_thread(self.db.save_forecast_request, user_db_id, region, response)
        except Exception:
            logger.exception("Не удалось сохранить запрос в историю")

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
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("history", self.history_command))
        application.add_handler(CommandHandler("users", self.users_command))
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

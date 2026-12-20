"""Форматирование ответов бота для Telegram."""

import html
import re
from datetime import datetime

MAX_MESSAGE_LENGTH = 2000
TOO_LONG_MESSAGE = (
    f"❌ Сообщение слишком длинное: максимум {MAX_MESSAGE_LENGTH} символов. "
    "Сократите текст и попробуйте снова."
)
FALLBACK_MESSAGE = "🎣 Напишите название города для прогноза или задайте вопрос о рыбалке."
EXAMPLE_TEXT = (
    "🎣 <b>Пример умного диалога:</b>\n\n"
    "👤 <b>Вы:</b> Москва\n🤖 <b>Бот:</b> Прогноз для Москвы...\n\n"
    "👤 <b>Вы:</b> Река Москва\n🤖 <b>Бот:</b> Для реки Москва рекомендую...\n\n"
    "👤 <b>Вы:</b> Где ловить щуку?\n🤖 <b>Бот:</b> Щуку на реке Москва лучше искать...\n\n"
    "👤 <b>Вы:</b> Какие воблеры использовать?\n🤖 <b>Бот:</b> Для щуки подойдут воблеры...\n\n"
    "<i>Попробуйте такой диалог с ботом!</i> 🎣"
)

WEATHER_EMOJI = [
    (('ясно', 'солн'), '☀️'), (('облач',), '☁️'), (('дожд', 'лив'), '🌧️'),
    (('снег',), '❄️'), (('туман',), '🌫️'), (('гроз',), '⛈️'),
]

def escape(value):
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



def format_date(day_str: str) -> str:
    try:
        return datetime.strptime(day_str, '%Y-%m-%d').strftime('%d.%m.%Y')
    except ValueError:
        return day_str

def weather_emoji(description: str) -> str:
    text = description.lower()
    for keywords, emoji in WEATHER_EMOJI:
        if any(keyword in text for keyword in keywords):
            return emoji
    return '🌤️'

def format_weather(weather: dict) -> str:
    lines = [f"🌤️ <b>Прогноз погоды для {escape(weather['location'])}</b>", ""]
    for day in weather['forecast']:
        lines += [f"📅 <b>{format_date(day['date'])}</b> {weather_emoji(day['weather'])}",
                  f"• {escape(day['weather'].capitalize())}",
                  f"• Температура: {day['temp_min']}°C...{day['temp_max']}°C",
                  f"• Давление: {day['pressure']} мм рт.ст.",
                  f"• Влажность: {day['humidity']}%", f"• Ветер: {day['wind_speed']} м/с"]
        if day['precipitation'] > 0:
            lines.append(f"• Осадки: {day['precipitation']} мм")
        lines.append('')
    return "\n".join(lines).rstrip()


def start_welcome(first_name: str, bot_name: str, forecast_days: int, stats):
    """Вернуть текст приветствия и клавиатуру команды /start."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    if stats and stats['total_requests'] > 0:
        last_request = (stats['last_request'].strftime('%d.%m.%Y %H:%M')
                        if stats['last_request'] else 'Нет')
        text = (
            f"🎣 Добро пожаловать обратно, {escape(first_name)}!\n\n"
            f"📊 <b>Ваша статистика:</b>\n"
            f"• Первый запуск: {stats['first_launch'].strftime('%d.%m.%Y')}\n"
            f"• Всего запросов: {stats['total_requests']}\n"
            f"• Последний запрос: {last_request}\n\n"
            "<b>Новый функционал:</b> Теперь можно задавать уточняющие вопросы!\n"
            "1. Запросите прогноз для региона\n"
            "2. Затем спросите про конкретный водоем, насадки или виды рыб\n\n"
            "Например: <b>Москва</b>, затем <b>Река Москва</b>, затем <b>Какие насадки?</b>"
        )
    else:
        text = (
            f"🎣 Привет, {escape(first_name)}!\n\n"
            f"Я — <b>{escape(bot_name)}</b>, твой умный помощник для рыбалки!\n\n"
            "📈 <b>Что я умею:</b>\n"
            f"• Анализировать погоду на {forecast_days} дней\n"
            "• Прогнозировать клев рыбы с помощью ИИ\n"
            "• Поддерживать диалог - задавайте уточняющие вопросы!\n\n"
            "🎯 <b>Новый функционал:</b>\n"
            "1. Запросите прогноз для региона (например: <b>Москва</b>)\n"
            "2. Затем можете уточнить:\n"
            "   • Конкретный водоем (река, озеро)\n"
            "   • Виды рыб\n   • Насадки и снасти\n   • Места ловли\n\n"
            "<b>Напишите название города, чтобы начать!</b>"
        )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 История запросов", callback_data="history")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
        [InlineKeyboardButton("🎣 Пример диалога", callback_data="example_dialog")],
    ])
    return text, keyboard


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


def help_text(bot_name: str) -> str:
    return HELP_TEXT.format(name=escape(bot_name))


def callback_screen(action: str, *, history: str, bot_name: str, example: str):
    """Вернуть текст известного callback-экрана или None для неизвестного."""
    if action == 'history':
        return history
    if action == 'help':
        return help_text(bot_name)
    if action == 'example_dialog':
        return example
    return None

"""Сценарий ответа на запрос погоды."""

import html
from typing import Awaitable, Callable, Dict, Optional, Tuple

from ..intent_analyzer import extract_city_from_query

INVALID_LOCATION_WORDS = {'на', 'в', 'для', 'по', 'у', 'с', 'за', 'какой', 'какая', 'эти', 'дни'}


async def handle_weather_request(
    update,
    analysis: Dict,
    *,
    reply: Callable[..., Awaitable],
    get_context: Callable[[int], Awaitable[Dict]],
    fetch_weather: Callable[[str, int, int, int], Awaitable[Tuple[Optional[Dict], Optional[str]]]],
    remember_weather: Callable[[int, Dict], Awaitable[None]],
    format_weather: Callable[[Dict], str],
) -> None:
    """Выполнить погодный сценарий, используя переданные адаптеры бота."""
    message = update.message
    user_id = update.effective_user.id

    location = analysis['location']
    if location and location.lower() in INVALID_LOCATION_WORDS:
        location = extract_city_from_query(message.text)

    if not location:
        context_data = await get_context(user_id)
        location = context_data.get('last_location')

    if not location or len(location) < 2:
        await reply(
            message,
            "🎣 Напишите название города для прогноза погоды. "
            "Укажите название явно, например: 'Лида' или 'Погода в Лиде'",
        )
        return

    await reply(message, f"🌤️ Ищу '{html.escape(str(location))}'...")
    weather, error = await fetch_weather(
        location,
        _start_offset(analysis['time_period']),
        analysis['days'],
        user_id,
    )
    if error:
        await reply(message, error)
        return

    await remember_weather(user_id, weather)
    await reply(message, format_weather(weather))


def _start_offset(time_period: Optional[str]) -> int:
    if time_period == 'tomorrow':
        return 1
    if time_period == 'day_after_tomorrow':
        return 2
    return 0

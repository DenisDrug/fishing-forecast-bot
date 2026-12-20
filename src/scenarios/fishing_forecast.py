"""Сценарий подготовки прогноза клева."""

from typing import Awaitable, Callable, Dict


async def handle_fishing_request(
    update,
    analysis: Dict,
    *,
    get_context: Callable[[int], Awaitable[Dict]],
    hit_groq_limit: Callable[[int], float],
    reply: Callable[..., Awaitable],
    fetch_weather: Callable[..., Awaitable],
    remember_weather: Callable[[int, Dict], Awaitable[None]],
    analyze_fishing: Callable[[Dict, str], Awaitable[str]],
    delete_quietly: Callable[..., Awaitable[None]],
    save_history: Callable[..., Awaitable[None]],
    make_rate_limit_message: Callable[[int, str, float], str],
    format_model_answer: Callable[[str], str],
    escape: Callable[[str], str],
    start_offset: Callable[[str], int],
    groq_limit: int,
) -> None:
    """Выполнить прогноз клева через переданные Telegram и API адаптеры."""
    message = update.message
    user = update.effective_user
    user_id = user.id
    query = message.text.strip()
    context_data = await get_context(user_id)
    location = analysis['location'] or context_data.get('last_location')
    if not location:
        await reply(
            message,
            "Для прогноза клева укажите место. Например: "
            "'Какой клев в Лиде?' или 'Будет ли рыба клевать завтра в Москве?'",
        )
        return

    wait = hit_groq_limit(user_id)
    if wait is not None:
        await reply(message, make_rate_limit_message(groq_limit, "к ИИ", wait))
        return

    thinking = await message.reply_text(f"🎣 Анализирую условия для рыбалки в {location}...")
    try:
        weather, error = await fetch_weather(
            location, start_offset(analysis['time_period']), analysis['days'], user_id
        )
        if error:
            await reply(message, error)
            return
        await remember_weather(user_id, weather)
        analysis_text = await analyze_fishing(weather, query)
    finally:
        await delete_quietly(thinking)

    response = (
        f"🎣 <b>Прогноз клева для {escape(weather['location'])}</b>\n\n"
        f"{format_model_answer(analysis_text)}"
    )
    await reply(message, response)
    await save_history(user, weather['location'], analysis_text)

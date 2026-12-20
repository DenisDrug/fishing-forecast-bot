"""Сценарий ответа ИИ на общий вопрос пользователя."""

import re
from typing import Awaitable, Callable, Dict

WEATHER_QUESTION_PATTERNS = (
    r'клев', r'клюет', r'ловить', r'рыбалк', r'ловится',
    r'на что ловить', r'какая рыба', r'в такую погоду',
    r'при такой температуре', r'завтра.*рыба', r'сегодня.*рыба',
    r'прогноз.*рыб', r'по клеву', r'клев.*будет',
)


def question_needs_weather(question: str) -> bool:
    text = question.lower()
    return any(re.search(pattern, text) for pattern in WEATHER_QUESTION_PATTERNS)


async def handle_ai_chat(
    update,
    question: str,
    analysis: Dict,
    *,
    hit_groq_limit: Callable[[int], float],
    get_context: Callable[[int], Awaitable[Dict]],
    answer_question: Callable[[str], Awaitable[str]],
    reply: Callable[..., Awaitable],
    delete_quietly: Callable[..., Awaitable[None]],
    save_history: Callable[..., Awaitable[None]],
    rate_limit_message: Callable[[int, str, float], str],
    format_answer: Callable[[str], str],
    groq_limit: int,
) -> None:
    """Выполнить AI-диалог с учётом лимита и последнего контекста погоды."""
    message = update.message
    user = update.effective_user
    user_id = user.id

    wait = hit_groq_limit(user_id)
    if wait is not None:
        await reply(message, rate_limit_message(groq_limit, "к ИИ", wait))
        return

    thinking = await message.reply_text("🤔 Думаю над ответом...")
    prompt = question
    context_data = await get_context(user_id)
    last_weather = context_data.get('last_weather')
    if last_weather and question_needs_weather(question):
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
    await delete_quietly(thinking)
    await reply(message, format_answer(answer))
    await save_history(user, question, answer)

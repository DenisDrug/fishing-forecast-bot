"""Подготовка входящего текста и выбор сценария обработки."""

from .intent_analyzer import analyze
from .request_router import route_request


def prepare_message(raw_text: str, max_length: int, analyzer=analyze):
    """Вернуть ошибку длины либо нормализованный текст, анализ и маршрут."""
    if len(raw_text) > max_length:
        return None, None, None, True
    text = raw_text.strip()
    analysis = analyzer(text)
    return text, analysis, route_request(text, analysis), False


async def dispatch(route, update, text, analysis, *, fishing, weather, ai_chat, fallback):
    """Передать классифицированный запрос соответствующему сценарию."""
    if route == 'fishing_forecast':
        await fishing(update, analysis)
    elif route == 'weather':
        await weather(update, analysis)
    elif route == 'ai_chat':
        await ai_chat(update, text, analysis)
    else:
        await fallback(update.message)

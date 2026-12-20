"""Выбор сценария обработки уже классифицированного запроса."""

from typing import Dict

from .intent_analyzer import is_forecast_request


def route_request(text: str, analysis: Dict) -> str:
    """Вернуть имя сценария: weather, fishing_forecast, ai_chat или fallback."""
    intent = analysis.get('intent')
    if intent == 'fishing_forecast' and (
        analysis.get('location') or is_forecast_request(text)
    ):
        return 'fishing_forecast'
    if intent == 'weather':
        return 'weather'
    if '?' in text or intent in ('general_question', 'fishing_forecast'):
        return 'ai_chat'
    return 'fallback'

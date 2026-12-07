"""Определение намерения и параметров запроса по тексту сообщения (без внешних зависимостей)"""
import logging
import re
from typing import Dict, Optional

logger = logging.getLogger(__name__)

FISHING_PATTERNS = [
    r'клев[ау]?', r'клюет', r'ловится', r'рыб[ауы]',
    r'прогноз.*клев', r'клев.*прогноз',
    r'мирн[аой]', r'хищн[аой][к]?', r'поймат[ься]',
    r'будет.*рыба', r'рыба.*будет', r'ловить.*завтра',
    r'как.*клюет', r'что.*по.*рыбе', r'какой.*клев',
]

WEATHER_PATTERNS = [
    r'погод[ауе]', r'температур[ау]', r'давлени[ея]', r'ветер',
    r'влажност[ьи]', r'осадк[ио]', r'облачност[ьи]',
    r'солн[еце]', r'дожд[ья]', r'снег', r'туман',
]

# Слова, которые не бывают названием места в запросе
REMOVE_WORDS = {
    'какая', 'какой', 'какое', 'какие', 'скажи', 'подскажи', 'покажи',
    'расскажи', 'погода', 'погоду', 'погодка', 'погодку', 'будет',
    'есть', 'дай', 'дайте', 'хочу', 'нужно', 'надо', 'можно',
    'посмотри', 'пожалуйста', 'а', 'и', 'или', 'но', 'что', 'как',
    'где', 'когда', 'зачем', 'почему', 'сколько',
    'при', 'каких', 'каком', 'условиях', 'условия', 'хороший', 'хорошая',
    'хорошо', 'клев', 'клёв', 'клюет', 'рыба', 'рыбалка', 'прогноз',
}
END_WORDS = {'на', 'в', 'для', 'по', 'у', 'с', 'за', 'из', 'от', 'до'}
INTERJECTIONS = {'ах', 'ох', 'эх', 'ух'}

# Слова, которые не являются городом (для быстрого поиска города в тексте)
NOT_CITIES = {
    'на', 'в', 'для', 'по', 'у', 'с', 'за', 'из', 'от', 'о',
    'какой', 'какая', 'какое', 'какие', 'будет', 'клев',
    'клюет', 'ловится', 'прогноз', 'погода', 'завтра',
    'сегодня', 'послезавтра', 'эти', 'дни', 'дня', 'а', 'и',
}

DAY_PHRASE_RE = re.compile(r'на\s+ближайшие?\s+(\d+)\s+дн[еяя]')
DAYS_PHRASE_RE = re.compile(r'на\s+(\d+)\s+дн[еяя]')
IN_PLACE_RE = re.compile(r'(?<![а-яё])в\s+([А-ЯЁа-яё][а-яё\-]+)', re.IGNORECASE)
FORECAST_REQUEST_RE = re.compile(r'прогноз|какой\s+(\S+\s+)?клев|клюет')


def _contains_any(text: str, patterns: list) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def extract_location(text: str) -> Optional[str]:
    """Название места из запроса: 'Какой клев в Лиде' -> 'Лиде', 'Минск' -> 'Минск'"""
    result_words = []
    for word in text.split():
        clean_word = word.strip(' ,.!?;:')
        if clean_word.lower() in REMOVE_WORDS:
            continue
        result_words.append(clean_word)

    if not result_words:
        return None

    cleaned_text = ' '.join(result_words)
    words = cleaned_text.split()
    if words and words[-1].lower() in END_WORDS:
        words = words[:-1]
    cleaned_text = ' '.join(words)

    final_words = cleaned_text.split()
    if len(final_words) == 1 and final_words[0][0].isupper():
        return final_words[0]

    match = IN_PLACE_RE.search(cleaned_text)
    if match:
        location = match.group(1)
        if location.lower() not in REMOVE_WORDS and location.lower() not in NOT_CITIES:
            return location

    for word in final_words:
        if word and word[0].isupper():
            if len(word) <= 2 or word.lower() in INTERJECTIONS:
                continue
            return word

    return None


def extract_time_period(text: str) -> Dict:
    """Период и количество дней из текста (text в нижнем регистре)"""
    result = {'period': 'today', 'days': 1}

    # "послезавтра" содержит "завтра", поэтому проверяем его первым
    if 'послезавтра' in text:
        result['period'] = 'day_after_tomorrow'
        result['days'] = 2
    elif 'завтра' in text:
        result['period'] = 'tomorrow'
        result['days'] = 1
    elif 'недел' in text:
        result['period'] = 'week'
        result['days'] = 7
    elif 'выходн' in text:
        result['period'] = 'weekend'
        result['days'] = 2

    for pattern in (DAY_PHRASE_RE, DAYS_PHRASE_RE):
        match = pattern.search(text)
        if match:
            result['days'] = min(int(match.group(1)), 10)
            result['period'] = f"{result['days']}_days"

    return result


def is_forecast_request(text: str) -> bool:
    """Просьба именно о прогнозе клева, а не общий вопрос про рыбалку"""
    return bool(FORECAST_REQUEST_RE.search(text.lower()))


def analyze(text: str) -> Dict:
    """Определяет намерение: fishing_forecast, weather или general_question"""
    text_lower = text.lower()

    intent = None
    if _contains_any(text_lower, FISHING_PATTERNS):
        intent = 'fishing_forecast'
    elif _contains_any(text_lower, WEATHER_PATTERNS):
        intent = 'weather'

    location = extract_location(text)
    time_info = extract_time_period(text_lower)

    if intent is None:
        intent = 'weather' if location else 'general_question'

    result = {
        'intent': intent,
        'location': location,
        'time_period': time_info['period'],
        'days': time_info['days'],
        'is_question': '?' in text_lower,
    }
    logger.debug("Анализ запроса '%s': %s", text, result)
    return result


def extract_city_from_query(text: str) -> str:
    """Первое слово, которое может быть городом (пропуская служебные слова)"""
    for word in text.split():
        word_clean = word.strip('.,!?;:')
        if word_clean.lower() in NOT_CITIES or len(word_clean) < 2:
            continue
        return word_clean
    return ""

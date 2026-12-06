"""Поиск населенных пунктов через OpenWeather Geocoding API"""
import asyncio
import logging
import re
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional

import aiohttp

from .config import config
from .http_client import http
from .morph_analyzer import normalize_toponym
from .utils import TTLCache

logger = logging.getLogger(__name__)

GEOCODE_CACHE_TTL_SECONDS = 24 * 3600
MATCH_THRESHOLD = 60

PRIORITY_COUNTRIES = ['BY', 'RU', 'UA', 'KZ', 'MD', 'LT', 'LV', 'EE', 'PL']
POPULAR_CITIES = {
    'лида': 'BY', 'гродно': 'BY', 'минск': 'BY', 'брест': 'BY',
    'гомель': 'BY', 'витебск': 'BY', 'могилев': 'BY',
    'москва': 'RU', 'санкт-петербург': 'RU', 'сочи': 'RU',
    'киев': 'UA', 'львов': 'UA', 'одесса': 'UA',
    'вильнюс': 'LT', 'каунас': 'LT', 'клайпеда': 'LT',
}
START_STOP_WORDS = {'в', 'на', 'для', 'около', 'возле', 'рядом', 'по', 'у', 'с'}
END_STOP_WORDS = {'на', 'в', 'для', 'по', 'у', 'с'}
COUNTRY_WORDS = {
    'беларусь', 'белоруссия', 'россия', 'украина', 'польша',
    'литва', 'латвия', 'эстония', 'казахстан',
}
CONSONANTS = set("bcdfghjklmnpqrstvwxz")
CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")

CYR_TO_LAT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd',
    'е': 'e', 'ё': 'e', 'ж': 'zh', 'з': 'z', 'и': 'i',
    'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n',
    'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't',
    'у': 'u', 'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch',
    'ш': 'sh', 'щ': 'shch', 'ъ': '', 'ы': 'y', 'ь': '',
    'э': 'e', 'ю': 'yu', 'я': 'ya', 'ў': 'w',
}
CYR_TO_LAT_BY = {
    **CYR_TO_LAT,
    'г': 'h', 'і': 'i',
}


def _map_letters(text: str, mapping: Dict[str, str]) -> str:
    return ''.join(mapping.get(ch.lower(), ch) for ch in text)


def transliterate(text: str) -> str:
    return _map_letters(text, CYR_TO_LAT)


def transliterate_by(text: str) -> str:
    """Белорусская латиница для геокодинга"""
    return _map_letters(text, CYR_TO_LAT_BY)


def transliterate_be(text: str) -> str:
    """Белорусская транслитерация с учетом мягких 'е' и 'ё'"""
    if not text:
        return text

    result = []
    for ch in text:
        lower = ch.lower()
        if lower in ('е', 'ё'):
            prev = result[-1][-1] if result and result[-1] else ''
            if lower == 'е':
                result.append('ye' if prev in CONSONANTS else 'e')
            else:
                result.append('yo' if prev in CONSONANTS else 'o')
        else:
            result.append(transliterate(ch))
    return ''.join(result)


def belarusianize(text: str) -> str:
    return text.replace('О', 'А').replace('о', 'а')


def _unique(items: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def add_case_variants(query: str) -> List[str]:
    """Варианты словоформы: 'Островце' -> 'Островца', 'Островец' и т.д."""
    q = query.strip()
    ql = q.lower()
    if len(q) < 3:
        return []

    variants = []
    if ql.endswith('е'):
        variants += [q[:-1] + 'а', q[:-1] + 'и']
    if ql.endswith('ца'):
        variants.append(q[:-2] + 'ец')
    if ql.endswith('я'):
        variants += [q[:-1], q[:-1] + 'ь']
    if ql.endswith('а'):
        variants.append(q[:-1])
    return _unique(variants)


def add_be_translit_variants(translit: str) -> List[str]:
    if not translit:
        return []

    lowered = translit.lower()
    variants = []
    if lowered.startswith('iv'):
        variants.append('iw' + lowered[2:])
    if 'vye' in lowered:
        variants.append(lowered.replace('vye', 'wye', 1))
    return variants


def search_variants(clean: str, country: Optional[str]) -> List[str]:
    """Варианты написания названия для запроса к геокодеру"""
    variants = [clean]
    variants += add_case_variants(clean)

    if CYRILLIC_RE.search(clean):
        variants.append(transliterate(clean))
        for variant in list(variants):
            if CYRILLIC_RE.search(variant):
                variants.append(transliterate(variant))

        if country == 'BY':
            belarusian = belarusianize(clean)
            be_translit = transliterate_be(belarusian)
            variants += [
                belarusian,
                transliterate(belarusian),
                transliterate_by(clean),
                transliterate_by(belarusian),
                be_translit,
            ]
            variants += add_be_translit_variants(be_translit)

    if clean.lower().endswith('е'):
        variants.append(clean[:-1] + 'а')

    return _unique(variants)


def clean_location_query(query: str) -> str:
    """Убирает предлоги, страны и знаки, приводит слова к именительному падежу"""
    words = [word.strip(' ,.;:!?') for word in query.split()]
    words = [word for word in words if word]

    if words and words[0].lower() in START_STOP_WORDS:
        words = words[1:]
    if words and (words[-1].lower() in END_STOP_WORDS or words[-1].isdigit()):
        words = words[:-1]
    words = [word for word in words if word.lower() not in COUNTRY_WORDS]

    return ' '.join(normalize_toponym(word) for word in words)


def _normalize_name(name: Optional[str]) -> str:
    return (name or '').lower().replace('ё', 'е')


def _result_names(result: Dict) -> List[str]:
    local_names = result.get('local_names', {})
    return [
        _normalize_name(local_names.get('ru', '')),
        _normalize_name(local_names.get('be', '')),
        _normalize_name(result.get('name', '')),
    ]


def _score_pair(query: str, name: str) -> int:
    if not name:
        return 0
    if query == name:
        return 100
    if query in name or name in query:
        return 90

    ratio = SequenceMatcher(None, query, name).ratio()
    if ratio >= 0.85:
        return 80
    if ratio >= 0.75:
        return 60
    if ratio >= 0.65:
        return 40
    return 0


def format_location(result: Dict) -> Dict:
    local_names = result.get('local_names', {})
    return {
        'name': result.get('name', ''),
        'local_name': local_names.get('ru', result.get('name', '')),
        'lat': result.get('lat'),
        'lon': result.get('lon'),
        'country': result.get('country', ''),
        'state': result.get('state', ''),
    }


def find_best_match(results: List[Dict], candidates: List[str],
                    country_hint: Optional[str] = None) -> Optional[Dict]:
    """Лучший результат геокодинга: сначала точное совпадение, затем нечеткое"""
    queries = [q for q in (_normalize_name(c) for c in candidates) if q]
    if not queries:
        return None

    filtered = [
        r for r in results
        if r.get('lat') is not None and r.get('lon') is not None
        and (not country_hint or r.get('country') == country_hint)
    ]

    for result in filtered:
        names = _result_names(result)
        if any(query in names for query in queries):
            return format_location(result)

    best_score = 0
    best_result = None
    for result in filtered:
        names = _result_names(result)
        for query in queries:
            score = max(_score_pair(query, name) for name in names)
            if score > best_score:
                best_score = score
                best_result = result

    if best_result is not None and best_score >= MATCH_THRESHOLD:
        return format_location(best_result)
    return None


class LocationResolver:
    def __init__(self):
        self._cache = TTLCache(maxsize=1000, ttl_seconds=GEOCODE_CACHE_TTL_SECONDS)

    async def resolve(self, query: str) -> Optional[Dict]:
        """Ищет населенный пункт: сначала по стране из словаря популярных городов и СНГ, затем глобально"""
        clean = clean_location_query(query)
        if not clean:
            return None

        countries = []
        popular = POPULAR_CITIES.get(clean.lower())
        if popular:
            countries.append(popular)
        countries += [country for country in PRIORITY_COUNTRIES if country not in countries]

        for country in countries:
            found = await self._search(clean, country)
            if found:
                return found

        return await self._search(clean, None)

    async def _search(self, clean: str, country: Optional[str]) -> Optional[Dict]:
        for variant in search_variants(clean, country):
            geo_query = f"{variant},{country}" if country else variant
            results = await self._geocode(geo_query)
            if not results:
                continue

            best = find_best_match(results, [clean, variant], country_hint=country)
            if best:
                return best
        return None

    async def _geocode(self, geo_query: str) -> List[Dict]:
        key = geo_query.lower()
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        params = {
            'q': geo_query,
            'limit': 10,
            'appid': config.OPENWEATHER_API_KEY,
            'lang': 'ru',
        }
        try:
            async with http.session().get(config.OPENWEATHER_GEO_URL, params=params) as response:
                if response.status != 200:
                    logger.warning("Геокодинг вернул HTTP %s для '%s'", response.status, geo_query)
                    return []
                data = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            logger.error("Ошибка геокодинга: %s", e)
            return []

        self._cache.set(key, data)
        return data

"""Чистые функции для прогноза погоды и фаз луны (без сети и конфигурации)"""
import math
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

HPA_TO_MMHG = 0.750062
SYNODIC_MONTH = 29.53058867
KNOWN_NEW_MOON = date(2000, 1, 6)

MOON_PHASES = [
    (1.84566, 'Новолуние'),
    (5.53699, 'Растущий серп'),
    (9.22831, 'Первая четверть'),
    (12.91963, 'Растущая луна'),
    (16.61096, 'Полнолуние'),
    (20.30228, 'Убывающая луна'),
    (23.99361, 'Последняя четверть'),
    (27.68493, 'Стареющий серп'),
]


def _average(values: List[float]) -> float:
    return sum(values) / len(values)


def aggregate_forecast(data: Dict) -> List[Dict]:
    """Группирует 3-часовые интервалы OpenWeather по местным датам города"""
    tz_offset = data.get('city', {}).get('timezone', 0)
    days: Dict[str, Dict[str, list]] = {}

    for item in data.get('list', []):
        local_time = datetime.fromtimestamp(item['dt'] + tz_offset, tz=timezone.utc)
        day = days.setdefault(local_time.strftime('%Y-%m-%d'), {
            'temps': [], 'pressure': [], 'humidity': [], 'wind': [],
            'clouds': [], 'weather': [], 'precipitation': [],
        })

        main = item['main']
        day['temps'].append(main['temp'])
        day['pressure'].append(main['pressure'])
        day['humidity'].append(main['humidity'])
        day['wind'].append(item.get('wind', {}).get('speed', 0))
        day['clouds'].append(item.get('clouds', {}).get('all', 0))
        day['weather'].append(item['weather'][0]['description'])
        day['precipitation'].append(item.get('rain', {}).get('3h', 0) + item.get('snow', {}).get('3h', 0))

    result = []
    for day_str in sorted(days):
        day = days[day_str]
        result.append({
            'date': day_str,
            'temp_min': round(min(day['temps']), 1),
            'temp_max': round(max(day['temps']), 1),
            'pressure': round(_average(day['pressure']) * HPA_TO_MMHG, 1),
            'humidity': round(_average(day['humidity'])),
            'wind_speed': round(_average(day['wind']), 1),
            'weather': Counter(day['weather']).most_common(1)[0][0],
            'clouds': round(_average(day['clouds'])),
            'precipitation': round(sum(day['precipitation']), 1),
        })
    return result


def slice_forecast(days: List[Dict], start_offset: int, count: int) -> List[Dict]:
    """Выбирает count дней, начиная с первого дня прогноза + start_offset"""
    if not days:
        return []

    ordered = sorted(days, key=lambda day: day['date'])
    start = date.fromisoformat(ordered[0]['date']) + timedelta(days=start_offset)
    picked = [day for day in ordered if date.fromisoformat(day['date']) >= start]
    return picked[:max(count, 1)]


def moon_phase_info(day_str: Optional[str]) -> str:
    """Фаза луны и освещенность на дату (YYYY-MM-DD)"""
    if not day_str:
        return "неизвестно"

    try:
        day = date.fromisoformat(day_str[:10])
    except ValueError:
        return "неизвестно"

    phase = (day - KNOWN_NEW_MOON).days % SYNODIC_MONTH
    name = next((title for limit, title in MOON_PHASES if phase < limit), 'Новолуние')
    illumination = round((1 - math.cos(2 * math.pi * phase / SYNODIC_MONTH)) / 2 * 100)
    return f"{name}, освещенность {illumination}%"

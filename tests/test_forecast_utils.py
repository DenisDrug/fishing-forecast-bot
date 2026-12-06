import unittest
from datetime import datetime, timezone

from src.forecast_utils import aggregate_forecast, moon_phase_info, slice_forecast


def _entry(ts, temp, weather='ясно', rain=0.0):
    return {
        'dt': ts,
        'main': {'temp': temp, 'pressure': 1013, 'humidity': 50},
        'wind': {'speed': 2.0},
        'clouds': {'all': 10},
        'weather': [{'description': weather}],
        'rain': {'3h': rain},
    }


def _ts(year, month, day, hour):
    return int(datetime(year, month, day, hour, tzinfo=timezone.utc).timestamp())


class AggregateForecastTest(unittest.TestCase):
    def test_groups_by_local_city_date(self):
        # Минск (UTC+3): 20:00 UTC - это 23:00 местного времени, 21:00 UTC - уже следующий день
        data = {
            'city': {'timezone': 3 * 3600},
            'list': [_entry(_ts(2026, 12, 6, 20), 1.0), _entry(_ts(2026, 12, 6, 21), 2.0)],
        }

        days = aggregate_forecast(data)

        self.assertEqual([day['date'] for day in days], ['2026-12-06', '2026-12-07'])

    def test_min_max_precipitation_and_weather(self):
        data = {
            'city': {'timezone': 0},
            'list': [
                _entry(_ts(2026, 12, 6, 9), 1.0, weather='дождь', rain=0.5),
                _entry(_ts(2026, 12, 6, 12), 5.0, weather='дождь', rain=1.5),
                _entry(_ts(2026, 12, 6, 15), 3.0, weather='ясно'),
            ],
        }

        day = aggregate_forecast(data)[0]

        self.assertEqual(day['temp_min'], 1.0)
        self.assertEqual(day['temp_max'], 5.0)
        self.assertEqual(day['precipitation'], 2.0)
        self.assertEqual(day['weather'], 'дождь')


class SliceForecastTest(unittest.TestCase):
    def setUp(self):
        self.days = [{'date': '2026-12-06'}, {'date': '2026-12-07'}, {'date': '2026-12-08'}]

    def test_tomorrow_only(self):
        picked = slice_forecast(self.days, 1, 1)

        self.assertEqual([day['date'] for day in picked], ['2026-12-07'])

    def test_all_days_from_today(self):
        self.assertEqual(len(slice_forecast(self.days, 0, 5)), 3)

    def test_empty_forecast(self):
        self.assertEqual(slice_forecast([], 0, 1), [])

    def test_date_beyond_forecast_gives_nothing(self):
        self.assertEqual(slice_forecast(self.days, 5, 1), [])


class MoonPhaseTest(unittest.TestCase):
    def test_new_moon_reference_date(self):
        self.assertTrue(moon_phase_info('2000-01-06').startswith('Новолуние'))

    def test_full_moon_about_two_weeks_later(self):
        self.assertTrue(moon_phase_info('2000-01-21').startswith('Полнолуние'))

    def test_unknown_date(self):
        self.assertEqual(moon_phase_info(None), 'неизвестно')
        self.assertEqual(moon_phase_info('не дата'), 'неизвестно')


if __name__ == '__main__':
    unittest.main()

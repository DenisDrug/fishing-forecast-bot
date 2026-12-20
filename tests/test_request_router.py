import unittest

from src.request_router import route_request


class RequestRouterTest(unittest.TestCase):
    def test_explicit_forecast_with_location(self):
        self.assertEqual(route_request('Какой клёв в Лиде?', {
            'intent': 'fishing_forecast', 'location': 'Лиде',
        }), 'fishing_forecast')

    def test_forecast_without_location(self):
        self.assertEqual(route_request('Какой клёв завтра?', {
            'intent': 'fishing_forecast', 'location': None,
        }), 'fishing_forecast')

    def test_weather_route(self):
        self.assertEqual(route_request('Погода в Минске', {
            'intent': 'weather', 'location': 'Минске',
        }), 'weather')

    def test_fishing_advice_route(self):
        self.assertEqual(route_request('Как ловить карася?', {
            'intent': 'general_question', 'location': None,
        }), 'ai_chat')

    def test_non_question_without_intent_falls_back(self):
        self.assertEqual(route_request('привет', {
            'intent': 'unknown', 'location': None,
        }), 'fallback')


if __name__ == '__main__':
    unittest.main()

import unittest

from src.intent_analyzer import analyze, extract_city_from_query, extract_location, is_forecast_request


class IntentAnalyzerTest(unittest.TestCase):
    def test_fishing_question_with_city_and_day(self):
        result = analyze("Какой клев завтра в Минске")

        self.assertEqual(result['intent'], 'fishing_forecast')
        self.assertEqual(result['location'], 'Минске')
        self.assertEqual(result['time_period'], 'tomorrow')
        self.assertEqual(result['days'], 1)

    def test_bare_city_is_weather_request(self):
        result = analyze("Лида")

        self.assertEqual(result['intent'], 'weather')
        self.assertEqual(result['location'], 'Лида')

    def test_day_after_tomorrow_is_not_tomorrow(self):
        result = analyze("Погода в Москве послезавтра")

        self.assertEqual(result['location'], 'Москве')
        self.assertEqual(result['time_period'], 'day_after_tomorrow')
        self.assertEqual(result['days'], 2)

    def test_number_of_days_phrase(self):
        result = analyze("Погода в Гомеле на 3 дня")

        self.assertEqual(result['location'], 'Гомеле')
        self.assertEqual(result['time_period'], '3_days')
        self.assertEqual(result['days'], 3)

    def test_lowercase_place_after_preposition(self):
        self.assertEqual(extract_location("погода в минске"), "минске")

    def test_word_containing_v_is_not_a_preposition(self):
        self.assertEqual(extract_location("клев Гродно"), "Гродно")

    def test_weather_word_without_place(self):
        result = analyze("погода")

        self.assertEqual(result['intent'], 'weather')
        self.assertIsNone(result['location'])

    def test_general_question(self):
        result = analyze("Как ловить щуку?")

        self.assertEqual(result['intent'], 'general_question')
        self.assertIsNone(result['location'])

    def test_extract_city_skips_service_words(self):
        self.assertEqual(extract_city_from_query("на Минск"), "Минск")

    def test_general_fishing_question_has_no_place(self):
        result = analyze("При каких условиях будет хороший клев?")

        self.assertIsNone(result['location'])
        self.assertFalse(is_forecast_request("При каких условиях будет хороший клев?"))

    def test_forecast_phrase_is_not_a_place(self):
        self.assertIsNone(extract_location("Прогноз клева"))
        self.assertIsNone(extract_location("Клюет ли сегодня?"))

    def test_forecast_request_without_place(self):
        self.assertTrue(is_forecast_request("Какой клев завтра?"))
        self.assertTrue(is_forecast_request("Прогноз клева"))
        self.assertTrue(is_forecast_request("Клюет ли сегодня?"))


if __name__ == '__main__':
    unittest.main()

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

    def test_fishing_advice_with_weather_phrase_is_general_question(self):
        result = analyze("Как ловить карася в такую погоду?")

        self.assertEqual(result['intent'], 'general_question')
        self.assertIsNone(result['location'])

    def test_similar_fishing_advice_questions_are_not_weather_requests(self):
        phrases = [
            "Как ловить щуку в дождь?",
            "Что лучше ловить в такую погоду?",
            "Какая наживка нужна в такую погоду?",
            "На что клюет карась в такую погоду?",
            "Где искать рыбу в такую погоду?",
            "Какие снасти использовать при таком ветре?",
            "Как влияет погода на клев?",
            "Какая рыба клюет в дождь?",
            "Расскажи про клев окуня при текущей погоде",
            "Что клюет в такую погоду?",
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                result = analyze(phrase)
                self.assertEqual(result['intent'], 'general_question')
                self.assertIsNone(result['location'])

    def test_generic_words_after_v_are_not_locations(self):
        phrases = [
            "Погода в субботу",
            "Погода в выходные",
            "Какая погода завтра?",
            "Погода в такую погоду",
            "Погода в эту субботу",
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                result = analyze(phrase)
                self.assertEqual(result['intent'], 'weather')
                self.assertIsNone(result['location'])

    def test_condition_phrase_does_not_hide_real_place(self):
        result = analyze("Как ловить карася в такую погоду в Минске?")

        self.assertEqual(result['intent'], 'general_question')
        self.assertEqual(result['location'], 'Минске')

    def test_weather_request_with_place_and_fishing_words_stays_weather(self):
        result = analyze("Какая погода в Москве для ловли щуки?")

        self.assertEqual(result['intent'], 'weather')
        self.assertEqual(result['location'], 'Москве')

    def test_forecast_in_weather_condition_with_place(self):
        result = analyze("Какой клев в такую погоду в Минске?")

        self.assertEqual(result['intent'], 'fishing_forecast')
        self.assertEqual(result['location'], 'Минске')

    def test_forecast_in_weather_condition_without_place_is_general(self):
        result = analyze("Какой клев в такую погоду?")

        self.assertEqual(result['intent'], 'general_question')
        self.assertIsNone(result['location'])

    def test_fish_names_are_not_locations(self):
        self.assertIsNone(extract_location("Поймать карася"))
        self.assertIsNone(extract_location("Как ловить судака"))
        self.assertEqual(extract_location("Погода в Судаке"), "Судаке")

    def test_city_extraction_skips_generic_words(self):
        self.assertEqual(extract_city_from_query("Погода в такую погоду"), "")
        self.assertEqual(extract_city_from_query("Погода в субботу"), "")


if __name__ == '__main__':
    unittest.main()

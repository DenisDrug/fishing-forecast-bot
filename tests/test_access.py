import unittest

from src.access import action_callback, display_name, parse_action_callback


class ActionCallbackTest(unittest.TestCase):
    def test_round_trip(self):
        data = action_callback('approve', 123456789)

        self.assertEqual(parse_action_callback(data), ('approve', 123456789))

    def test_foreign_or_broken_data_is_rejected(self):
        self.assertIsNone(parse_action_callback("history"))
        self.assertIsNone(parse_action_callback("acc:drop:1"))
        self.assertIsNone(parse_action_callback("acc:approve:abc"))
        self.assertIsNone(parse_action_callback("acc:approve"))
        self.assertIsNone(parse_action_callback(None))


class DisplayNameTest(unittest.TestCase):
    def test_full_name_with_username(self):
        row = {'telegram_id': 1, 'first_name': 'Денис', 'last_name': 'Иванов', 'username': 'd'}

        self.assertEqual(display_name(row), "Денис Иванов @d")

    def test_falls_back_to_id(self):
        row = {'telegram_id': 42, 'first_name': None, 'last_name': None, 'username': None}

        self.assertEqual(display_name(row), "42")


if __name__ == '__main__':
    unittest.main()

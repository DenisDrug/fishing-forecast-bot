import json
import unittest

from tests import stubs  # noqa: F401  (заглушки, если пакеты не установлены)

from src.database import (
    DELETE_USER_CONTEXT_SQL,
    GET_USER_CONTEXT_SQL,
    SAVE_USER_CONTEXT_SQL,
    SCHEMA_STATEMENTS,
    Database,
)


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.conn.executed.append((sql, params))
        if sql == GET_USER_CONTEXT_SQL:
            self._row = self.conn.row

    def fetchone(self):
        return self._row


class FakeConnection:
    closed = 0

    def __init__(self, row=None):
        self.row = row
        self.executed = []

    def cursor(self, *args, **kwargs):
        return FakeCursor(self)


class DatabaseContextTest(unittest.TestCase):
    def make_db(self, row=None):
        db = Database()
        db.conn = FakeConnection(row)
        return db

    def test_schema_creates_context_table(self):
        self.assertTrue(any('fishing_user_context' in statement
                            for statement in SCHEMA_STATEMENTS))

    def test_save_user_context_upserts_serialized_weather(self):
        db = self.make_db()
        weather = {'location': 'Лида, Беларусь', 'temp_min': -2}

        db.save_user_context(50, 'Лида', weather)

        sql, params = db.conn.executed[-1]
        self.assertEqual(sql, SAVE_USER_CONTEXT_SQL)
        self.assertIn('ON CONFLICT (telegram_id) DO UPDATE', sql)
        self.assertEqual(params['telegram_id'], 50)
        self.assertEqual(params['last_location'], 'Лида')
        self.assertEqual(json.loads(params['last_weather']), weather)

    def test_save_user_context_truncates_long_location(self):
        db = self.make_db()
        db.save_user_context(50, 'Л' * 300, None)

        _, params = db.conn.executed[-1]
        self.assertEqual(len(params['last_location']), 200)
        self.assertIsNone(params['last_weather'])

    def test_get_user_context_returns_none_when_missing(self):
        db = self.make_db(row=None)

        self.assertIsNone(db.get_user_context(50))
        sql, params = db.conn.executed[-1]
        self.assertEqual(sql, GET_USER_CONTEXT_SQL)
        self.assertEqual(params, (50,))

    def test_get_user_context_decodes_json_string(self):
        row = {
            'last_location': 'Лида',
            'last_weather': json.dumps({'location': 'Лида, Беларусь'}),
        }
        db = self.make_db(row=row)

        self.assertEqual(db.get_user_context(50), {
            'last_location': 'Лида',
            'last_weather': {'location': 'Лида, Беларусь'},
        })

    def test_get_user_context_returns_json_object(self):
        row = {
            'last_location': 'Лида',
            'last_weather': {'location': 'Лида, Беларусь', 'temp_min': -2},
        }
        db = self.make_db(row=row)

        self.assertEqual(db.get_user_context(50), row)

    def test_clear_user_context_deletes_row(self):
        db = self.make_db()

        db.clear_user_context(50)

        self.assertEqual(db.conn.executed[-1], (DELETE_USER_CONTEXT_SQL, (50,)))


if __name__ == '__main__':
    unittest.main()

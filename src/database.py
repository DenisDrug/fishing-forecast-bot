import json
import logging
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import psycopg2
from psycopg2.extras import RealDictCursor

from .config import config

logger = logging.getLogger(__name__)

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS fishing_users (
        id SERIAL PRIMARY KEY,
        telegram_id BIGINT UNIQUE NOT NULL,
        username VARCHAR(100),
        first_name VARCHAR(100),
        last_name VARCHAR(100),
        first_launch_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        total_requests INTEGER DEFAULT 0,
        last_request_date TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fishing_forecasts (
        id SERIAL PRIMARY KEY,
        user_id INTEGER REFERENCES fishing_users(id) ON DELETE CASCADE,
        region VARCHAR(100) NOT NULL,
        request_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        weather_data JSONB,
        ai_response TEXT,
        forecast_quality VARCHAR(20),
        confidence REAL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_fishing_forecasts_user_id ON fishing_forecasts(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_fishing_forecasts_request_date ON fishing_forecasts(request_date DESC)",
]

UPSERT_USER_SQL = """
    INSERT INTO fishing_users
        (telegram_id, username, first_name, last_name, first_launch_date, last_request_date)
    VALUES
        (%(telegram_id)s, %(username)s, %(first_name)s, %(last_name)s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
    ON CONFLICT (telegram_id) DO UPDATE SET
        username = COALESCE(EXCLUDED.username, fishing_users.username),
        first_name = COALESCE(EXCLUDED.first_name, fishing_users.first_name),
        last_name = COALESCE(EXCLUDED.last_name, fishing_users.last_name),
        last_request_date = CURRENT_TIMESTAMP
    RETURNING id
"""

INSERT_FORECAST_SQL = """
    WITH new_forecast AS (
        INSERT INTO fishing_forecasts
            (user_id, region, request_date, weather_data, ai_response, forecast_quality, confidence)
        VALUES
            (%(user_id)s, %(region)s, %(request_date)s, %(weather_data)s, %(ai_response)s, %(quality)s, %(confidence)s)
        RETURNING id
    ), updated_user AS (
        UPDATE fishing_users
        SET total_requests = total_requests + 1, last_request_date = %(request_date)s
        WHERE id = %(user_id)s
    )
    SELECT id FROM new_forecast
"""


class Database:
    """Работа с PostgreSQL. Соединение открывается при первом обращении и восстанавливается после обрыва."""

    def __init__(self):
        self.conn = None

    def _connect(self):
        self._reset()
        self.conn = psycopg2.connect(
            host=config.DB_HOST,
            port=config.DB_PORT,
            database=config.DB_NAME,
            user=config.DB_USER,
            password=config.DB_PASSWORD
        )
        self.conn.autocommit = True
        logger.info("Подключено к PostgreSQL: %s:%s/%s", config.DB_HOST, config.DB_PORT, config.DB_NAME)

    def _reset(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
        self.conn = None

    def _run(self, operation: Callable):
        """Выполняет операцию; при обрыве соединения переподключается и повторяет один раз"""
        for attempt in (1, 2):
            if self.conn is None or self.conn.closed:
                self._connect()
            try:
                return operation(self.conn)
            except (psycopg2.OperationalError, psycopg2.InterfaceError):
                self._reset()
                if attempt == 2:
                    raise
                logger.warning("Соединение с PostgreSQL потеряно, переподключаюсь")

    def init_tables(self):
        """Создание таблиц и индексов, если их еще нет"""
        def create(conn):
            with conn.cursor() as cursor:
                for statement in SCHEMA_STATEMENTS:
                    cursor.execute(statement)

        self._run(create)
        logger.info("Таблицы PostgreSQL инициализированы")

    def save_user(self, user: Dict[str, Any]) -> int:
        """Создает или обновляет пользователя, возвращает внутренний id"""
        params = {
            'telegram_id': user['telegram_id'],
            'username': user.get('username'),
            'first_name': user.get('first_name'),
            'last_name': user.get('last_name'),
        }

        def save(conn):
            with conn.cursor() as cursor:
                cursor.execute(UPSERT_USER_SQL, params)
                return cursor.fetchone()[0]

        return self._run(save)

    def get_user_stats(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        def fetch(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT first_launch_date AS first_launch,
                           total_requests,
                           last_request_date AS last_request
                    FROM fishing_users
                    WHERE telegram_id = %s
                    """,
                    (telegram_id,)
                )
                row = cursor.fetchone()
                return dict(row) if row else None

        return self._run(fetch)

    def save_forecast_request(self, user_db_id: int, region: str, ai_response: str,
                              weather_data: Any = None, quality: Optional[str] = None,
                              confidence: Optional[float] = None) -> int:
        """Сохраняет запрос в историю и увеличивает счетчик запросов пользователя"""
        params = {
            'user_id': user_db_id,
            'region': region[:100],
            'request_date': datetime.now(),
            'weather_data': json.dumps(weather_data) if weather_data is not None else None,
            'ai_response': ai_response,
            'quality': quality,
            'confidence': confidence,
        }

        def save(conn):
            with conn.cursor() as cursor:
                cursor.execute(INSERT_FORECAST_SQL, params)
                return cursor.fetchone()[0]

        return self._run(save)

    def get_history(self, telegram_id: int, limit: int = 10) -> List[Dict[str, Any]]:
        def fetch(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT f.id, f.region, f.request_date AS date,
                           f.forecast_quality AS quality, f.confidence
                    FROM fishing_forecasts f
                    JOIN fishing_users u ON u.id = f.user_id
                    WHERE u.telegram_id = %s
                    ORDER BY f.request_date DESC
                    LIMIT %s
                    """,
                    (telegram_id, limit)
                )
                return [dict(row) for row in cursor.fetchall()]

        return self._run(fetch)

    def close(self):
        if self.conn is not None:
            self._reset()
            logger.info("Соединение с PostgreSQL закрыто")

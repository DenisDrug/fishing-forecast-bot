import json
import logging
import threading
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
    """
    CREATE TABLE IF NOT EXISTS fishing_user_context (
        telegram_id BIGINT PRIMARY KEY,
        last_location VARCHAR(200),
        last_weather JSONB,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
]

ACCESS_TABLE_SQL = """
    CREATE TABLE fishing_access (
        telegram_id BIGINT PRIMARY KEY,
        status VARCHAR(20) NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
        username VARCHAR(100),
        first_name VARCHAR(100),
        last_name VARCHAR(100),
        requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        decided_at TIMESTAMP,
        decided_by BIGINT
    )
"""

# Пользователи, которые уже работали с ботом до появления контроля доступа, остаются одобренными
ACCESS_BACKFILL_SQL = """
    INSERT INTO fishing_access (telegram_id, status, username, first_name, last_name, decided_at)
    SELECT telegram_id, 'approved', username, first_name, last_name, CURRENT_TIMESTAMP
    FROM fishing_users
"""

CREATE_ACCESS_REQUEST_SQL = """
    INSERT INTO fishing_access (telegram_id, status, username, first_name, last_name)
    VALUES (%(telegram_id)s, 'pending', %(username)s, %(first_name)s, %(last_name)s)
    ON CONFLICT (telegram_id) DO NOTHING
"""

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

SAVE_USER_CONTEXT_SQL = """
    INSERT INTO fishing_user_context (telegram_id, last_location, last_weather, updated_at)
    VALUES (%(telegram_id)s, %(last_location)s, %(last_weather)s, CURRENT_TIMESTAMP)
    ON CONFLICT (telegram_id) DO UPDATE SET
        last_location = EXCLUDED.last_location,
        last_weather = EXCLUDED.last_weather,
        updated_at = CURRENT_TIMESTAMP
"""

GET_USER_CONTEXT_SQL = """
    SELECT last_location, last_weather
    FROM fishing_user_context
    WHERE telegram_id = %s
"""

DELETE_USER_CONTEXT_SQL = "DELETE FROM fishing_user_context WHERE telegram_id = %s"


class Database:
    """Работа с PostgreSQL. Соединение открывается при первом обращении и восстанавливается после обрыва."""

    def __init__(self):
        self.conn = None
        # Операции идут из нескольких потоков (asyncio.to_thread), соединение общее
        self._lock = threading.RLock()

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
        with self._lock:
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

                cursor.execute("SELECT to_regclass('fishing_access') IS NOT NULL")
                if not cursor.fetchone()[0]:
                    cursor.execute(ACCESS_TABLE_SQL)
                    cursor.execute(ACCESS_BACKFILL_SQL)
                    logger.info("Создана таблица доступа fishing_access, старые пользователи одобрены")

        self._run(create)
        logger.info("Таблицы PostgreSQL инициализированы")

    def get_access_status(self, telegram_id: int) -> Optional[str]:
        """pending / approved / rejected или None, если пользователь еще не подавал запрос"""
        def fetch(conn):
            with conn.cursor() as cursor:
                cursor.execute("SELECT status FROM fishing_access WHERE telegram_id = %s", (telegram_id,))
                row = cursor.fetchone()
                return row[0] if row else None

        return self._run(fetch)

    def create_access_request(self, user: Dict[str, Any]) -> bool:
        """Создает запрос на доступ; True, если запрос создан впервые"""
        params = {
            'telegram_id': user['telegram_id'],
            'username': user.get('username'),
            'first_name': user.get('first_name'),
            'last_name': user.get('last_name'),
        }

        def create(conn):
            with conn.cursor() as cursor:
                cursor.execute(CREATE_ACCESS_REQUEST_SQL, params)
                return cursor.rowcount == 1

        return self._run(create)

    def set_access_status(self, telegram_id: int, status: str, admin_id: int) -> bool:
        """Одобряет или отклоняет пользователя; False, если такого пользователя нет"""
        def update(conn):
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE fishing_access
                    SET status = %s, decided_at = CURRENT_TIMESTAMP, decided_by = %s
                    WHERE telegram_id = %s
                    """,
                    (status, admin_id, telegram_id)
                )
                return cursor.rowcount == 1

        return self._run(update)

    def delete_access(self, telegram_id: int) -> bool:
        """Удаляет запись доступа; профиль и история пользователя сохраняются"""
        def delete(conn):
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM fishing_access WHERE telegram_id = %s", (telegram_id,))
                return cursor.rowcount == 1

        return self._run(delete)

    def get_access(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        def fetch(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT telegram_id, status, username, first_name, last_name, requested_at
                    FROM fishing_access
                    WHERE telegram_id = %s
                    """,
                    (telegram_id,)
                )
                row = cursor.fetchone()
                return dict(row) if row else None

        return self._run(fetch)

    def list_access(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Пользователи с доступом и запросами: сначала ожидающие одобрения"""
        def fetch(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT telegram_id, status, username, first_name, last_name, requested_at
                    FROM fishing_access
                    ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                             requested_at DESC
                    LIMIT %s
                    """,
                    (limit,)
                )
                return [dict(row) for row in cursor.fetchall()]

        return self._run(fetch)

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

    def save_user_context(self, telegram_id: int, last_location: Optional[str],
                          last_weather: Optional[Dict[str, Any]]) -> None:
        """Сохраняет последнее место и погоду пользователя для уточняющих вопросов"""
        params = {
            'telegram_id': telegram_id,
            'last_location': last_location[:200] if last_location else None,
            'last_weather': (json.dumps(last_weather, ensure_ascii=False)
                             if last_weather is not None else None),
        }

        def save(conn):
            with conn.cursor() as cursor:
                cursor.execute(SAVE_USER_CONTEXT_SQL, params)

        self._run(save)

    def get_user_context(self, telegram_id: int) -> Optional[Dict[str, Any]]:
        """Возвращает сохраненный контекст пользователя или None"""
        def fetch(conn):
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(GET_USER_CONTEXT_SQL, (telegram_id,))
                row = cursor.fetchone()
                if not row:
                    return None
                weather = row['last_weather']
                if isinstance(weather, str):
                    try:
                        weather = json.loads(weather)
                    except ValueError:
                        weather = None
                return {
                    'last_location': row['last_location'],
                    'last_weather': weather,
                }

        return self._run(fetch)

    def clear_user_context(self, telegram_id: int) -> None:
        """Удаляет сохраненный контекст пользователя"""
        def delete(conn):
            with conn.cursor() as cursor:
                cursor.execute(DELETE_USER_CONTEXT_SQL, (telegram_id,))

        self._run(delete)

    def close(self):
        with self._lock:
            if self.conn is not None:
                self._reset()
                logger.info("Соединение с PostgreSQL закрыто")

# Fishing Forecast Bot

Telegram-бот: прогноз погоды и клева рыбы для населенного пункта. Погода — OpenWeather,
анализ клева и ответы на вопросы — Groq, история запросов — PostgreSQL.

## Структура

| Файл | Назначение |
| --- | --- |
| `bot.py` | Точка входа, логирование, код выхода при ошибке |
| `src/bot_handlers.py` | Команды, сообщения, кнопки, отправка HTML-ответов |
| `src/intent_analyzer.py` | Определение намерения, места и периода по тексту (без зависимостей) |
| `src/location_resolver.py` | Поиск места через OpenWeather Geocoding, варианты написания, кэш |
| `src/weather_service.py` | Прогноз по координатам, кэш, агрегация по местным дням |
| `src/forecast_utils.py` | Чистые функции: агрегация, срез по датам, фаза луны |
| `src/fishing_forecaster.py` | Промпт для клева и запасной прогноз без ИИ |
| `src/ai_chat_handler.py` | Ответы на общие вопросы |
| `src/groq_client.py` | Общий асинхронный клиент Groq |
| `src/database.py` | PostgreSQL: пользователи, история, переподключение после обрыва |
| `src/http_client.py` | Общая aiohttp-сессия |
| `src/config.py` | Конфигурация из переменных окружения |
| `tests/` | Модульные тесты (только стандартная библиотека) |

## Переменные окружения

Задаются в `.env` (файл не хранится в репозитории):

- обязательные: `TELEGRAM_BOT_TOKEN`, `OPENWEATHER_API_KEY`, `GROQ_API_KEY`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
- необязательные: `DB_HOST` (по умолчанию `localhost`), `DB_PORT` (`5432`), `GROQ_MODEL`
  (`openai/gpt-oss-120b`), `FORECAST_DAYS` (`5`), `FISHING_FORECAST_MAX_TOKENS` (`1500`)

## Запуск

```sh
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python bot.py
```

При запуске таблицы PostgreSQL создаются автоматически. Если переменные не заданы или база
недоступна, бот завершается с ненулевым кодом выхода.

## Тесты

```sh
python -m unittest discover -s tests -t .
```

Тесты не обращаются к сети, Telegram и базе данных.

## Деплой

Workflow `.github/workflows/deploy.yml`: сначала запускаются тесты, затем деплой на сервер
по SSH и перезапуск сервиса `fishing-forecast-bot.service` через systemd. Деплой идет через окружение
`production`: включите в GitHub **Required reviewers**, чтобы каждый деплой требовал подтверждения.

Версию Python в workflow (`3.12`) сверьте с версией на сервере.

#!/usr/bin/env python3
"""
Telegram-бот: прогноз клева рыбы
"""
import logging
import sys

from src.bot_handlers import FishingForecastBot


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        FishingForecastBot().run()
    except KeyboardInterrupt:
        logging.info("Бот остановлен пользователем")
    except Exception:
        logging.exception("Критическая ошибка")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

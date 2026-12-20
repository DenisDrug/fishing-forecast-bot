"""Ограничение частоты запросов на пользователя"""
import time
from collections import defaultdict, deque
from typing import Callable, DefaultDict, Deque, Optional

MAX_MESSAGE_LENGTH = 2000
RATE_LIMIT_WINDOW_SECONDS = 60
OPENWEATHER_REQUESTS_PER_MINUTE = 10
GROQ_REQUESTS_PER_MINUTE = 5


def rate_limit_message(limit: int, what: str, wait_seconds: float) -> str:
    """Сформировать понятное сообщение о временном ограничении."""
    import math

    seconds = max(1, math.ceil(wait_seconds))
    return (f"⏳ Слишком много запросов {what}: не более {limit} в минуту. "
            f"Попробуйте снова через {seconds} сек.")


class PerUserRateLimiter:
    """Скользящее окно: не более max_requests запросов за period_seconds на пользователя"""

    def __init__(self, max_requests: int, period_seconds: float = 60.0,
                 clock: Callable[[], float] = time.monotonic):
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if period_seconds <= 0:
            raise ValueError("period_seconds must be > 0")
        self._max_requests = max_requests
        self._period = period_seconds
        self._clock = clock
        self._requests: DefaultDict[int, Deque[float]] = defaultdict(deque)

    @property
    def max_requests(self) -> int:
        return self._max_requests

    def hit(self, user_id: int) -> Optional[float]:
        """Учитывает запрос пользователя.

        Возвращает None, если запрос разрешен, иначе — через сколько секунд
        можно повторить. Отклоненные запросы в окно не засчитываются.
        """
        now = self._clock()
        timestamps = self._requests[user_id]
        cutoff = now - self._period
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if len(timestamps) >= self._max_requests:
            return max(timestamps[0] + self._period - now, 0.0)
        timestamps.append(now)
        return None

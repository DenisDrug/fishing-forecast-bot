import html
import re
import time
from collections import OrderedDict
from typing import Any, List

TELEGRAM_MESSAGE_LIMIT = 4000

_TAG_RE = re.compile(r'<[^>]+>')


class TTLCache:
    """Кэш с ограничением размера и временем жизни записей"""

    def __init__(self, maxsize: int, ttl_seconds: float):
        self._data = OrderedDict()
        self._maxsize = maxsize
        self._ttl = ttl_seconds

    def get(self, key: Any, default: Any = None) -> Any:
        item = self._data.get(key)
        if item is None:
            return default

        stored_at, value = item
        if time.monotonic() - stored_at > self._ttl:
            self._data.pop(key, None)
            return default

        self._data.move_to_end(key)
        return value

    def set(self, key: Any, value: Any):
        self._data[key] = (time.monotonic(), value)
        self._data.move_to_end(key)
        while len(self._data) > self._maxsize:
            self._data.popitem(last=False)

    def pop(self, key: Any, default: Any = None) -> Any:
        item = self._data.pop(key, None)
        return default if item is None else item[1]


def split_text(text: str, limit: int = TELEGRAM_MESSAGE_LIMIT) -> List[str]:
    """Делит текст на части, не длиннее limit символов, по границам строк"""
    parts = []
    current = ""

    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]

        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate

    if current or not parts:
        parts.append(current)
    return parts


def strip_html(text: str) -> str:
    """Убирает HTML-теги, оставляя текст"""
    return html.unescape(_TAG_RE.sub('', text))

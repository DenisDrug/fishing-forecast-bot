import asyncio
import logging
from typing import Dict, List

import aiohttp

from .config import config
from .http_client import http

logger = logging.getLogger(__name__)


class GroqError(Exception):
    """Ошибка запроса к Groq API"""


class GroqClient:
    """Асинхронный клиент Groq (OpenAI-совместимый chat completions)"""

    async def chat(self, messages: List[Dict[str, str]], *, temperature: float,
                   max_tokens: int, timeout: float) -> str:
        if not config.GROQ_API_KEY:
            raise GroqError("GROQ_API_KEY не задан")

        payload = {
            "model": config.GROQ_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {config.GROQ_API_KEY}"}

        try:
            async with http.session().post(
                config.GROQ_API_URL,
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as response:
                if response.status != 200:
                    body = await response.text()
                    raise GroqError(f"HTTP {response.status}: {body[:200]}")
                data = await response.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise GroqError(f"сетевая ошибка: {e}") from e

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise GroqError("неожиданный формат ответа") from e

        content = (content or "").strip()
        if not content:
            raise GroqError("пустой ответ модели")
        return content


groq = GroqClient()

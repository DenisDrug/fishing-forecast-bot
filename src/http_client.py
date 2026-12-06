import aiohttp


class HttpClient:
    """Общая aiohttp-сессия для всех внешних запросов (создается в работающем event loop)"""

    def __init__(self):
        self._session = None

    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
        return self._session

    async def close(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None


http = HttpClient()

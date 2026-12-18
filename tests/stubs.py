"""Заглушки внешних пакетов для тестов, если они не установлены.

В CI устанавливаются настоящие зависимости, и заглушки не используются.
Локально без установки пакетов тесты обработчиков запускаются на заглушках.
"""
import importlib.util
import sys
import types


def _module(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    return module


class _Filter:
    def __and__(self, other):
        return self

    def __invert__(self):
        return self


class _Button:
    def __init__(self, text, callback_data=None):
        self.text = text
        self.callback_data = callback_data


class _Markup:
    def __init__(self, inline_keyboard):
        self.inline_keyboard = inline_keyboard


class _Update:
    ALL_TYPES = []


class _BadRequest(Exception):
    pass


class _TelegramError(Exception):
    pass


class _Application:
    @staticmethod
    def builder():
        return _Application()


def install_if_missing():
    if importlib.util.find_spec('telegram') is not None:
        return

    _module('dotenv', load_dotenv=lambda *a, **k: None)
    _module('aiohttp', ClientError=Exception, ClientSession=object, ClientTimeout=lambda **k: None)
    _module('pymorphy3', MorphAnalyzer=lambda: None)
    _module('psycopg2', OperationalError=Exception, InterfaceError=Exception, connect=None)
    _module('psycopg2.extras', RealDictCursor=object)
    _module('telegram', Update=_Update, InlineKeyboardButton=_Button, InlineKeyboardMarkup=_Markup,
            Message=object, User=object)
    _module('telegram.constants', ParseMode=types.SimpleNamespace(HTML='HTML'))
    _module('telegram.error', BadRequest=_BadRequest, TelegramError=_TelegramError)
    _module('telegram.ext', Application=_Application, CallbackQueryHandler=object, CommandHandler=object,
            ContextTypes=types.SimpleNamespace(DEFAULT_TYPE=object), MessageHandler=object,
            filters=types.SimpleNamespace(TEXT=_Filter(), COMMAND=_Filter()))


install_if_missing()

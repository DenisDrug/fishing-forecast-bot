"""Ответ пользователю на необработанные ошибки Telegram-бота."""

import logging

from telegram import Update
from telegram.error import TelegramError

logger = logging.getLogger(__name__)
ERROR_MESSAGE = "❌ Произошла непредвиденная ошибка. Попробуйте еще раз или обратитесь к разработчику."


async def handle_error(update, context) -> None:
    logger.error("Ошибка в обработчике бота", exc_info=context.error)
    if not isinstance(update, Update) or update.effective_chat is None:
        return
    try:
        await context.bot.send_message(chat_id=update.effective_chat.id, text=ERROR_MESSAGE)
    except TelegramError as error:
        logger.error("Не удалось отправить сообщение об ошибке: %s", error)

"""Уведомления администратора о запросах доступа."""

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from .access import callback

logger = logging.getLogger(__name__)


async def notify_access_request(user, admin_id: int, send_html, error_logger=logger) -> None:
    username = f" @{user.username}" if user.username else ""
    text = ("🔔 <b>Запрос на доступ к боту</b>\n\n"
            f"👤 {user.full_name}{username}\n🆔 <code>{user.id}</code>")
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Добавить", callback_data=callback('approve', user.id)),
        InlineKeyboardButton("❌ Отказать", callback_data=callback('reject', user.id)),
    ]])
    if not await send_html(admin_id, text, keyboard):
        error_logger.error("Администратор %s не получил запрос на доступ от %s. "
                           "Откройте бота под админ-аккаунтом и нажмите /start.", admin_id, user.id)

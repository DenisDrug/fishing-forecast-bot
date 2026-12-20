"""Регистрация команд и callback-маршрутов Telegram-бота."""

from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters


def register_handlers(application, bot) -> None:
    application.add_handler(CommandHandler("start", bot.start_command))
    application.add_handler(CommandHandler("help", bot.help_command))
    application.add_handler(CommandHandler("history", bot.history_command))
    application.add_handler(CommandHandler("users", bot.users_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, bot.handle_message))
    application.add_handler(CallbackQueryHandler(bot.handle_callback))
    application.add_error_handler(bot.error_handler)

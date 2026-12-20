"""Построение экранов управления доступом для администратора."""

from typing import Dict, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def menu_view(rows, *, statuses, titles, callback) -> Tuple[str, InlineKeyboardMarkup]:
    counts = {status: sum(1 for row in rows if row['status'] == status) for status in titles}
    text = (
        "👥 <b>Управление доступом</b>\n\n"
        f"⏳ Ждут одобрения: {counts[statuses['pending']]}\n"
        f"✅ С доступом: {counts[statuses['approved']]}\n"
        f"⛔ Отказано: {counts[statuses['rejected']]}"
    )
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("📋 Список пользователей", callback_data=callback('list'))
    ]])
    return text, keyboard


def list_view(rows, *, icons, display_name, callback) -> Tuple[str, InlineKeyboardMarkup]:
    text = ("📋 Пользователей с запросами пока нет." if not rows else
            f"📋 <b>Пользователи ({len(rows)})</b>\nНажмите на пользователя, чтобы открыть карточку.")
    keyboard = [[InlineKeyboardButton(
        f"{icons[row['status']]} {display_name(row)}"[:60],
        callback_data=callback('user', row['telegram_id']),
    )] for row in rows]
    keyboard.append([InlineKeyboardButton("⬅️ В меню", callback_data=callback('menu'))])
    return text, InlineKeyboardMarkup(keyboard)


def card_view(row: Dict, *, titles, statuses, callback, display_name, escape) -> Tuple[str, InlineKeyboardMarkup]:
    telegram_id, status = row['telegram_id'], row['status']
    text = (f"👤 <b>{escape(display_name(row))}</b>\n🆔 <code>{telegram_id}</code>\n"
            f"Статус: {titles[status]}\nЗапрос: {row['requested_at']:%d.%m.%Y %H:%M}")
    actions = {
        statuses['pending']: [('approve', "✅ Одобрить"), ('reject', "❌ Отказать")],
        statuses['approved']: [('reject', "⛔ Отказать")],
        statuses['rejected']: [('approve', "✅ Одобрить")],
    }[status]
    buttons = [InlineKeyboardButton(label, callback_data=callback(action, telegram_id))
               for action, label in actions]
    keyboard = [buttons,
                [InlineKeyboardButton("🗑 Удалить", callback_data=callback('ask_delete', telegram_id))],
                [InlineKeyboardButton("⬅️ К списку", callback_data=callback('list'))]]
    return text, InlineKeyboardMarkup(keyboard)


def confirm_delete_view(row: Dict, *, callback, display_name, escape) -> Tuple[str, InlineKeyboardMarkup]:
    user_id = row['telegram_id']
    text = (f"🗑 Удалить пользователя <b>{escape(display_name(row))}</b>?\n\n"
            "Доступ к боту будет снят. Профиль и история запросов сохранятся.")
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("⚠️ Да, удалить", callback_data=callback('delete', user_id))],
        [InlineKeyboardButton("Отмена", callback_data=callback('user', user_id))],
    ])
    return text, keyboard

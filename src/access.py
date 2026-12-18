"""Доступ пользователей к боту: статусы и данные для кнопок администратора"""
from typing import Optional, Tuple

PENDING = 'pending'
APPROVED = 'approved'
REJECTED = 'rejected'

STATUS_TITLES = {
    PENDING: '⏳ ждет одобрения',
    APPROVED: '✅ доступ есть',
    REJECTED: '⛔ отказано',
}

ACTION_CALLBACKS = ('approve', 'reject', 'delete')
CALLBACK_PREFIX = 'acc:'


def action_callback(action: str, telegram_id: int) -> str:
    return f"acc:{action}:{telegram_id}"


def parse_action_callback(data: str) -> Optional[Tuple[str, int]]:
    """'acc:approve:123' -> ('approve', 123); чужие или испорченные данные -> None"""
    parts = (data or '').split(':')
    if len(parts) != 3 or parts[0] != 'acc' or parts[1] not in ACTION_CALLBACKS:
        return None
    if not parts[2].isdigit():
        return None
    return parts[1], int(parts[2])


def display_name(row: dict) -> str:
    name = ' '.join(part for part in (row.get('first_name'), row.get('last_name')) if part)
    if row.get('username'):
        name = f"{name} @{row['username']}".strip()
    return name or str(row['telegram_id'])

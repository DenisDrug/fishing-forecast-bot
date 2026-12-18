"""Доступ пользователей к боту: статусы и данные для меню администратора"""
from typing import Optional, Tuple

PENDING = 'pending'
APPROVED = 'approved'
REJECTED = 'rejected'

STATUS_TITLES = {
    PENDING: '⏳ ждет одобрения',
    APPROVED: '✅ доступ есть',
    REJECTED: '⛔ отказано',
}
STATUS_ICONS = {PENDING: '⏳', APPROVED: '✅', REJECTED: '⛔'}

CALLBACK_PREFIX = 'acc:'
ACTIONS_WITHOUT_ID = {'menu', 'list'}
ACTIONS_WITH_ID = {'user', 'ask_delete', 'approve', 'reject', 'delete'}


def callback(action: str, telegram_id: Optional[int] = None) -> str:
    if telegram_id is None:
        return f"{CALLBACK_PREFIX}{action}"
    return f"{CALLBACK_PREFIX}{action}:{telegram_id}"


def parse_callback(data: str) -> Optional[Tuple[str, Optional[int]]]:
    """'acc:approve:123' -> ('approve', 123), 'acc:list' -> ('list', None); чужие данные -> None"""
    parts = (data or '').split(':')
    if len(parts) < 2 or parts[0] != 'acc':
        return None

    action = parts[1]
    if action in ACTIONS_WITHOUT_ID and len(parts) == 2:
        return action, None
    if action in ACTIONS_WITH_ID and len(parts) == 3 and parts[2].isdigit():
        return action, int(parts[2])
    return None


def display_name(row: dict) -> str:
    name = ' '.join(part for part in (row.get('first_name'), row.get('last_name')) if part)
    if row.get('username'):
        name = f"{name} @{row['username']}".strip()
    return name or str(row['telegram_id'])

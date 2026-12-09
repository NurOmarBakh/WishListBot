"""Напоминания о днях рождения.

Раз в час бот проверяет всех, у кого указан ДР. Если до ближайшего ДР осталось
не больше дней, чем друг выбрал в настройках, другу уходит одно напоминание
с wishlist. Отправленные напоминания записываются в birthday_notices, поэтому
после перезапуска повторов нет, а пропущенные (бот был выключен) догоняются.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import Bot

from bot.db import Database
from bot.formatting import birthday_notice_text
from bot.handlers.friends import safe_send
from bot.parsing import next_birthday

log = logging.getLogger(__name__)

CHECK_INTERVAL_MINUTES = 60
# Не будим людей ночью: шлём только с этого часа по местному времени.
SEND_FROM_HOUR = 9


def today_in(tz: str) -> datetime:
    return datetime.now(ZoneInfo(tz))


async def send_birthday_reminders(bot: Bot, db: Database, today: date) -> int:
    sent = 0
    for person in await db.users_with_birthday():
        occurrence = next_birthday(person.birthday, today)
        days_left = (occurrence - today).days
        items = None
        for friend in await db.friends_of(person.id):
            if days_left > friend.remind_days_before:
                continue
            if await db.notice_sent(person.id, friend.id, occurrence.isoformat()):
                continue
            if items is None:
                items = await db.list_items(person.id, "wish")
            if await safe_send(bot, friend.id, birthday_notice_text(person, days_left, items)):
                sent += 1
            # Отмечаем и при ошибке доставки (бот заблокирован): повтор не поможет.
            await db.mark_notice(person.id, friend.id, occurrence.isoformat())
    return sent


async def birthday_job(bot: Bot, db: Database, tz: str) -> None:
    now = today_in(tz)
    if now.hour < SEND_FROM_HOUR:
        return
    try:
        count = await send_birthday_reminders(bot, db, now.date())
        if count:
            log.info("Отправлено напоминаний о ДР: %s", count)
    except Exception:
        log.exception("Ошибка при рассылке напоминаний о ДР")

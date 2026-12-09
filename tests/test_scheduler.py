from datetime import date

from bot.scheduler import send_birthday_reminders


async def _setup(db):
    await db.create_user(1, "Аня", "KZT", "12-15")  # именинница
    await db.create_user(2, "Боря", "KZT")
    await db.create_user(3, "Вика", "KZT")
    await db.update_user(3, remind_days_before=1)
    await db.add_friend(1, 2)
    await db.add_friend(1, 3)
    await db.add_item(1, "wish", "Наушники", price=50000)
    await db.add_item(1, "must", "Секретная зарядка")


async def test_reminder_sent_once_within_window(db, bot):
    await _setup(db)
    # 9 декабря: до ДР 6 дней. Боре (7 дней) пора, Вике (1 день) рано.
    assert await send_birthday_reminders(bot, db, date(2026, 12, 9)) == 1
    chat_id, text = bot.send_message.call_args.args
    assert chat_id == 2
    assert "Аня" in text and "через 6 дней" in text
    assert "Наушники" in text and "Секретная" not in text  # must-have не раскрываем

    # Повторная проверка в тот же день и на следующий — без повторов.
    assert await send_birthday_reminders(bot, db, date(2026, 12, 9)) == 0
    assert await send_birthday_reminders(bot, db, date(2026, 12, 10)) == 0

    # За день до ДР — очередь Вики.
    assert await send_birthday_reminders(bot, db, date(2026, 12, 14)) == 1
    assert bot.send_message.call_args.args[0] == 3
    assert "завтра" in bot.send_message.call_args.args[1]


async def test_next_year_reminded_again(db, bot):
    await _setup(db)
    await send_birthday_reminders(bot, db, date(2026, 12, 9))
    await send_birthday_reminders(bot, db, date(2026, 12, 14))
    assert await send_birthday_reminders(bot, db, date(2027, 12, 10)) == 1


async def test_no_birthday_no_friends(db, bot):
    await db.create_user(1, "Аня", "KZT", "12-10")
    assert await send_birthday_reminders(bot, db, date(2026, 12, 9)) == 0
    bot.send_message.assert_not_called()

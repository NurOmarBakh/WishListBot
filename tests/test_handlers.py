from types import SimpleNamespace

from bot.handlers import add_item, friends, items, start
from bot.main import build_dispatcher
from bot.states import AddItem, Onboarding
from tests.conftest import all_texts, make_callback, make_message


def test_dispatcher_builds():
    dp = build_dispatcher()
    assert len(dp.sub_routers) == 7


async def test_onboarding_full(db, state, bot):
    msg = make_message("/start")
    await start.cmd_start(msg, SimpleNamespace(args=None), db, state, bot, user=None)
    assert await state.get_state() == Onboarding.name.state

    await start.typed_name(make_message("Аня"), state)
    assert await state.get_state() == Onboarding.birthday.state

    await start.typed_birthday(make_message("25.11"), state)
    assert await state.get_state() == Onboarding.currency.state

    await start.pick_currency(make_callback("ob:cur:skip"), db, state, bot, "KZT")
    user = await db.get_user(1)
    assert user.name == "Аня" and user.birthday == "11-25" and user.currency == "KZT"
    assert await state.get_state() == Onboarding.friend_code.state

    done = make_callback("ob:friend:skip")
    await start.skip_friend(done, db, state)
    assert await state.get_state() is None
    assert user.friend_code in all_texts(done.message)


async def test_deep_link_makes_friends(db, state, bot):
    friend = await db.create_user(2, "Боря", "KZT")
    await start.cmd_start(make_message("/start"), SimpleNamespace(args=friend.friend_code),
                          db, state, bot, user=None)
    await start.typed_name(make_message("Аня"), state)
    await start.skip_birthday(make_callback("ob:bday:skip"), state)
    await start.pick_currency(make_callback("ob:cur:USD"), db, state, bot, "KZT")
    assert await db.are_friends(1, 2)
    assert await state.get_state() is None
    bot.send_message.assert_called_once()  # Боре пришло уведомление
    assert bot.send_message.call_args.args[0] == 2


async def test_add_item_quiz_and_save(db, state, bot):
    user = await db.create_user(1, "Аня", "KZT")
    await db.update_user(1, hourly_rate=2000)
    user = await db.get_user(1)
    await db.create_user(2, "Боря", "KZT")
    await db.add_friend(1, 2)
    await db.set_subscribed(2, 1, True)

    # Обычный текст вне сценария — это название вещи.
    await add_item.free_text(make_message("Наушники"), state, user, db, bot)
    assert await state.get_state() == AddItem.price.state
    await add_item.typed_price(make_message("50к"), state, user)
    assert await state.get_state() == AddItem.draft.state

    await add_item.start_quiz(make_callback("d:quiz"), state, db, user)
    assert await state.get_state() == AddItem.quiz.state
    await add_item.answer_question(make_callback("q:buy"), state, db, user)
    await add_item.answer_question(make_callback("q:dont"), state, db, user)
    await add_item.answer_question(make_callback("q:skip"), state, db, user)
    result = make_callback("q:finish")
    await add_item.finish_quiz(result, state, db)
    assert "1 за покупку · 1 против" in all_texts(result.message)

    await add_item.save_item(make_callback("d:save:wish"), state, db, user, bot)
    assert await state.get_state() is None
    [item] = await db.list_items(1, "wish")
    assert item.title == "Наушники" and item.price == 50000
    assert await db.answer_counts(item.id) == (1, 1)
    # Подписчик получил уведомление.
    assert bot.send_message.call_args.args[0] == 2
    assert "Наушники" in bot.send_message.call_args.args[1]


async def test_work_hours_shown_in_question(db, state):
    await db.create_user(1, "Аня", "KZT")
    await db.update_user(1, hourly_rate=2000)
    user = await db.get_user(1)
    questions = await db.list_questions(1)
    work_q = next(q for q in questions if q.kind == "work_hours")
    for q in questions:
        if q.id != work_q.id:
            await db.update_question(q.id, enabled=0)
    await state.update_data(draft={"title": "Наушники", "price": 50000, "priority": 2})
    await state.set_state(AddItem.draft)
    cb = make_callback("d:quiz")
    await add_item.start_quiz(cb, state, db, user)
    assert "25 ч работы" in all_texts(cb.message)


async def test_quick_save_to_must(db, state, bot):
    user = await db.create_user(1, "Аня", "KZT")
    await add_item.start_add(make_message(), state, user, title="Зарядка")
    await add_item.no_price(make_callback("d:noprice"), state, user)
    await add_item.save_item(make_callback("d:save:must"), state, db, user, bot)
    assert [i.title for i in await db.list_items(1, "must")] == ["Зарядка"]
    bot.send_message.assert_not_called()


async def test_free_text_friend_code(db, state, bot):
    user = await db.create_user(1, "Аня", "KZT")
    friend = await db.create_user(2, "Боря", "KZT")
    await add_item.free_text(make_message(friend.friend_code), state, user, db, bot)
    assert await db.are_friends(1, 2)
    assert await state.get_state() is None


async def test_cannot_open_foreign_item(db, state):
    await db.create_user(1, "Аня", "KZT")
    other = await db.create_user(2, "Боря", "KZT")
    item_id = await db.add_item(2, "must", "Чужое")
    cb = make_callback(f"i:open:{item_id}")
    await items.open_item(cb, db, await db.get_user(1), state)
    assert cb.answer.call_args.kwargs.get("show_alert") is True
    assert other.id == 2


async def test_friend_wishlist_hides_must(db, state):
    user = await db.create_user(1, "Аня", "KZT")
    await db.create_user(2, "Боря", "KZT")
    await db.add_friend(1, 2)
    await db.add_item(2, "wish", "Велосипед")
    await db.add_item(2, "must", "Лекарства")
    cb = make_callback("f:open:2")
    await friends.open_friend(cb, db, user)
    text = all_texts(cb.message)
    assert "Велосипед" in text and "Лекарства" not in text


async def test_edit_price(db, state):
    user = await db.create_user(1, "Аня", "KZT")
    item_id = await db.add_item(1, "wish", "Книга", price=5000)
    await items.ask_value(make_callback(f"e:price:{item_id}"), db, user, state)
    await items.typed_value(make_message("7 500"), db, user, state)
    assert (await db.get_item(item_id)).price == 7500
    await items.set_priority(make_callback(f"e:prio:{item_id}:1"), db, user)
    assert (await db.get_item(item_id)).priority == 1


async def test_remind_presets_and_custom(db, state):
    from bot.formatting import remind_human
    from bot.handlers import settings

    user = await db.create_user(1, "Аня", "KZT")
    await settings.set_remind(make_callback("s:remind:30"), db, user)
    assert (await db.get_user(1)).remind_days_before == 30
    assert remind_human(30) == "за месяц" and remind_human(1) == "за день"

    await settings.ask_custom_remind(make_callback("s:remind:custom"), state)
    bad = make_message("сто")
    await settings.typed_value(bad, db, user, state)
    assert "от 0 до 90" in all_texts(bad)
    await settings.typed_value(make_message("120"), db, user, state)
    assert (await db.get_user(1)).remind_days_before == 30  # не сохранилось

    ok = make_message("14")
    await settings.typed_value(ok, db, user, state)
    assert (await db.get_user(1)).remind_days_before == 14
    assert "за 14 дней" in all_texts(ok)
    assert await state.get_state() is None


async def test_income_salary_replaces_rate(db, state):
    from bot.formatting import item_card
    from bot.handlers import settings

    user = await db.create_user(1, "Аня", "KZT")
    await settings.ask_value(make_callback("s:hourly_rate"), state)
    await settings.typed_value(make_message("2000"), db, user, state)
    assert (await db.get_user(1)).hourly_rate == 2000

    await settings.ask_value(make_callback("s:monthly_salary"), state)
    bad = make_message("много")
    await settings.typed_value(bad, db, user, state)
    assert "400 000" in all_texts(bad)
    await settings.typed_value(make_message("400к"), db, user, state)
    user = await db.get_user(1)
    assert user.monthly_salary == 400000 and user.hourly_rate is None

    item = await db.get_item(await db.add_item(1, "wish", "Наушники", price=50000))
    assert "2,6 рабочего дня · 13% зарплаты" in item_card(item, user, (0, 0))

    screen = make_callback("s:income")
    await settings.show_income(screen, user, state)
    assert "зарплата 400 000 ₸/мес" in all_texts(screen.message)

    await settings.clear_income(make_callback("s:income:clear"), db, user)
    user = await db.get_user(1)
    assert user.monthly_salary is None and user.hourly_rate is None


async def test_work_question_uses_salary(db, state):
    await db.create_user(1, "Аня", "KZT")
    await db.update_user(1, monthly_salary=400000)
    user = await db.get_user(1)
    for q in await db.list_questions(1):
        if q.kind != "work_hours":
            await db.update_question(q.id, enabled=0)
    await state.update_data(draft={"title": "Наушники", "price": 50000, "priority": 2})
    await state.set_state(AddItem.draft)
    cb = make_callback("d:quiz")
    await add_item.start_quiz(cb, state, db, user)
    assert "2,6 рабочего дня · 13% зарплаты" in all_texts(cb.message)

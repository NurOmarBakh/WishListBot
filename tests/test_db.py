import pytest

from bot.questions import DEFAULT_QUESTIONS


async def test_create_user_seeds_questions(db):
    user = await db.create_user(1, "Аня", "KZT", "11-25")
    assert user.friend_code.startswith("WISH-") and len(user.friend_code) == 9
    questions = await db.list_questions(1)
    assert len(questions) == len(DEFAULT_QUESTIONS)
    assert any(q.kind == "work_hours" for q in questions)
    assert (await db.get_user_by_code(user.friend_code.lower())).id == 1


async def test_friends_are_mutual(db):
    await db.create_user(1, "Аня", "KZT")
    await db.create_user(2, "Боря", "RUB")
    assert await db.add_friend(1, 2) is True
    assert await db.add_friend(2, 1) is False
    assert [f.id for f, _ in await db.list_friends(1)] == [2]
    assert [f.id for f, _ in await db.list_friends(2)] == [1]
    await db.set_subscribed(1, 2, True)
    assert await db.subscribers_of(2) == [1]
    assert await db.subscribers_of(1) == []
    await db.remove_friend(2, 1)
    assert await db.list_friends(1) == []
    with pytest.raises(ValueError):
        await db.add_friend(1, 1)


async def test_items_lifecycle(db):
    await db.create_user(1, "Аня", "KZT")
    q = (await db.list_questions(1))[0]
    a = await db.add_item(1, "wish", "Наушники", price=50000, priority=1,
                          answers={q.id: "buy"})
    b = await db.add_item(1, "wish", "Книга", price=5000, priority=3)
    await db.add_item(1, "must", "Зарядка", price=7000)
    assert [i.id for i in await db.list_items(1, "wish")] == [a, b]
    assert await db.answer_counts(a) == (1, 0)

    await db.update_item(b, list="must")
    assert [i.title for i in await db.list_items(1, "must")] == ["Зарядка", "Книга"]

    await db.close_item(a, "gifted")
    assert await db.list_items(1, "wish") == []
    archived = await db.archive_items(1)
    assert archived[0].status == "gifted" and archived[0].closed_at
    await db.restore_item(a)
    assert (await db.get_item(a)).status == "active"

    await db.delete_item(a)
    assert await db.get_item(a) is None


async def test_reset_questions_keeps_answer_history(db):
    await db.create_user(1, "Аня", "KZT")
    q = (await db.list_questions(1))[0]
    item = await db.add_item(1, "wish", "Вещь", answers={q.id: "dont"})
    await db.reset_questions(1)
    assert await db.answer_counts(item) == (0, 1)


async def test_question_management(db):
    await db.create_user(1, "Аня", "KZT")
    qid = await db.add_question(1, "Это на распродаже?", "Нет", "Да")
    questions = await db.list_questions(1)
    assert questions[-1].id == qid
    await db.move_question_up(qid)
    assert (await db.list_questions(1))[-2].id == qid
    await db.update_question(qid, enabled=0)
    assert qid not in [q.id for q in await db.list_questions(1, enabled_only=True)]


def test_yes_always_means_buy():
    yes_no = [q for q in DEFAULT_QUESTIONS if {q[1], q[2]} == {"Да", "Нет"}]
    assert yes_no and all(buy == "Да" for _, buy, _, _ in yes_no)


async def test_old_question_texts_migrated(db, tmp_path):
    await db.create_user(1, "Аня", "KZT")
    q = (await db.list_questions(1))[2]
    await db.update_question(q.id, text="У меня уже есть что-то похожее?",
                             buy_answer="Нет", dont_answer="Да")
    await db.close()
    await db.connect()
    q = await db.get_question(q.id)
    assert (q.text, q.buy_answer, q.dont_answer) == ("Ничего похожего у меня ещё нет?", "Да", "Нет")


async def test_regenerate_code(db):
    user = await db.create_user(1, "Аня", "KZT")
    new = await db.regenerate_code(1)
    assert new != user.friend_code
    assert await db.get_user_by_code(user.friend_code) is None


async def test_old_db_gets_salary_column(tmp_path):
    import aiosqlite

    from bot.db import Database

    path = str(tmp_path / "old.db")
    async with aiosqlite.connect(path) as conn:  # база без колонки monthly_salary
        await conn.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, birthday TEXT,"
            " currency TEXT NOT NULL, friend_code TEXT NOT NULL UNIQUE, hourly_rate REAL,"
            " remind_days_before INTEGER NOT NULL DEFAULT 7, created_at TEXT NOT NULL)"
        )
        await conn.execute(
            "INSERT INTO users VALUES (1, 'Аня', NULL, 'KZT', 'WISH-AAAA', 2000, 7, 'x')"
        )
        await conn.commit()
    db = Database(path)
    await db.connect()
    user = await db.get_user(1)
    assert user.hourly_rate == 2000 and user.monthly_salary is None
    await db.update_user(1, monthly_salary=400000, hourly_rate=None)
    assert (await db.get_user(1)).monthly_salary == 400000
    await db.close()

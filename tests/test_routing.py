"""Апдейты идут через настоящий Dispatcher: проверяем middleware и порядок роутеров."""
from datetime import datetime

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, GetMe, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User as TgUser

from bot.main import build_dispatcher


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self._msg_id = 100

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, GetMe):
            return TgUser(id=42, is_bot=True, first_name="Bot", username="wish_test_bot")
        if isinstance(method, SendMessage):
            self._msg_id += 1
            return Message(message_id=self._msg_id, date=datetime.now(),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        return True

    async def stream_content(self, *a, **kw):  # pragma: no cover
        yield b""

    async def close(self):
        pass

    def texts(self):
        return [c.text for c in self.calls if isinstance(c, SendMessage)]


@pytest.fixture
def env(db):
    session = FakeSession()
    bot = Bot("42:TEST", session=session)
    dp = build_dispatcher(db)
    counter = iter(range(1, 10_000))

    async def send(text, user_id=1):
        msg = Message(message_id=next(counter), date=datetime.now(),
                      chat=Chat(id=user_id, type="private"),
                      from_user=TgUser(id=user_id, is_bot=False, first_name="Аня"), text=text)
        await dp.feed_update(bot, Update(update_id=next(counter), message=msg))

    async def press(data, user_id=1):
        msg = Message(message_id=next(counter), date=datetime.now(),
                      chat=Chat(id=user_id, type="private"), text="x")
        cb = CallbackQuery(id=str(next(counter)), chat_instance="c", data=data, message=msg,
                           from_user=TgUser(id=user_id, is_bot=False, first_name="Аня"))
        await dp.feed_update(bot, Update(update_id=next(counter), callback_query=cb))

    return session, send, press


async def test_unregistered_user_asked_to_start(env):
    session, send, press = env
    await send("Наушники")
    assert "/start" in session.texts()[-1]
    await press("menu:wish")
    alert = [c for c in session.calls if isinstance(c, AnswerCallbackQuery)][-1]
    assert "/start" in alert.text


async def test_full_flow_through_dispatcher(env, db):
    session, send, press = env
    await send("/start")
    await send("Аня")
    await send("25.11")
    await press("ob:cur:KZT")
    await press("ob:friend:skip")
    user = await db.get_user(1)
    assert user is not None and user.birthday == "11-25"

    # Обычный текст → новая вещь, меню-кнопка прерывает ввод.
    await send("Наушники")
    await send("💫 Wishlist")
    assert "Wishlist" in session.texts()[-1]

    await send("Наушники")
    await send("50к")
    await press("d:save:wish")
    assert [i.title for i in await db.list_items(1, "wish")] == ["Наушники"]

    await send("/share")
    assert "Наушники" in session.texts()[-1]
    assert user.friend_code in session.texts()[-1]


async def test_stale_button(env, db):
    session, send, press = env
    await db.create_user(1, "Аня", "KZT")
    await press("d:save:wish")  # черновика нет
    alert = [c for c in session.calls if isinstance(c, AnswerCallbackQuery)][-1]
    assert "не работает" in alert.text

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery

from bot.db import Database


@pytest.fixture
async def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def state():
    return FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=1, user_id=1))


@pytest.fixture
def bot():
    b = MagicMock()
    b.send_message = AsyncMock()
    return b


def make_message(text="", user_id=1, first_name="Аня", photo=None, caption=None):
    msg = MagicMock()
    msg.text = text
    msg.photo = photo
    msg.caption = caption
    msg.from_user.id = user_id
    msg.from_user.first_name = first_name
    msg.chat.type = "private"
    msg.answer = AsyncMock()
    msg.answer_photo = AsyncMock()
    msg.edit_text = AsyncMock()
    msg.edit_reply_markup = AsyncMock()
    msg.delete = AsyncMock()
    msg.bot = None
    return msg


def make_callback(data, user_id=1, message=None):
    cb = MagicMock()
    cb.__class__ = CallbackQuery  # чтобы isinstance(cb, CallbackQuery) был True
    cb.data = data
    cb.from_user.id = user_id
    cb.from_user.first_name = "Аня"
    cb.answer = AsyncMock()
    cb.message = message or make_message(user_id=user_id)
    cb.message.photo = None
    return cb


def all_texts(msg) -> str:
    calls = msg.answer.call_args_list + msg.edit_text.call_args_list
    return "\n".join(str(c.args[0]) for c in calls if c.args)

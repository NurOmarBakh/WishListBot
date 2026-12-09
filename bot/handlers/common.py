from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject

log = logging.getLogger(__name__)

CAPTION_LIMIT = 1000


class UserMiddleware(BaseMiddleware):
    """Подставляет зарегистрированного пользователя в data["user"].

    Пока человек не прошёл знакомство (/start), пропускаем только сам /start
    и шаги знакомства, остальным подсказываем нажать /start.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.chat.type != "private":
            return None
        from_user = data.get("event_from_user")
        db = data["db"]
        user = await db.get_user(from_user.id) if from_user else None
        data["user"] = user
        if user is None and not _allowed_unregistered(event, data.get("raw_state")):
            if isinstance(event, Message):
                await event.answer("Сначала давай познакомимся: нажми /start")
            elif isinstance(event, CallbackQuery):
                await event.answer("Сначала нажми /start", show_alert=True)
            return None
        return await handler(event, data)


def _allowed_unregistered(event: TelegramObject, raw_state: str | None) -> bool:
    if raw_state and raw_state.startswith("Onboarding:"):
        return True
    if isinstance(event, Message):
        return bool(event.text and event.text.startswith("/start"))
    if isinstance(event, CallbackQuery):
        return bool(event.data and event.data.startswith("ob:"))
    return False


async def respond(
    event: Message | CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | Any = None,
    photo: str | None = None,
    replace: bool = True,
    answer_callback: bool = True,
) -> None:
    """Показать экран.

    Из кнопки: по возможности меняет текущее сообщение, чтобы чат не засорялся.
    Если там фото (или нужно фото), удаляет старое и шлёт новое.
    """
    if isinstance(event, CallbackQuery):
        if answer_callback:
            await event.answer()
        msg = event.message
        if msg is None:
            return
        if replace and photo is None and msg.photo is None:
            try:
                await msg.edit_text(text, reply_markup=reply_markup)
                return
            except TelegramBadRequest as exc:
                if "not modified" in str(exc):
                    return
        if replace:
            try:
                await msg.delete()
            except TelegramBadRequest:
                pass
        target = msg
    else:
        target = event
    if photo:
        await target.answer_photo(photo, caption=text[:CAPTION_LIMIT], reply_markup=reply_markup)
    else:
        await target.answer(text, reply_markup=reply_markup)


def cb_int(cb: CallbackQuery, index: int = -1) -> int:
    return int((cb.data or "").split(":")[index])

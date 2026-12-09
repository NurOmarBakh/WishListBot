"""Главное меню: кнопки, команды и inline-кнопки «menu:*». Прерывают любой незаконченный ввод."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, User
from bot.handlers import add_item, friends, items, settings
from bot.handlers.start import HOWTO

router = Router(name="nav")
fallback = Router(name="fallback")


def build_router() -> Router:
    return router


def build_fallback() -> Router:
    return fallback


async def open_section(
    section: str, event: Message | CallbackQuery, db: Database, user: User, state: FSMContext
) -> None:
    await state.clear()
    message = event if isinstance(event, Message) else event.message
    if section == "add":
        if isinstance(event, CallbackQuery):
            await event.answer()
        if message:
            await add_item.start_add(message, state, user)
    elif section in ("wish", "must"):
        await items.show_list(event, db, user, section)
    elif section == "archive":
        await items.show_archive(event, db, user)
    elif section == "friends":
        await friends.show_friends(event, db, user)
    elif section == "share":
        if isinstance(event, CallbackQuery):
            await event.answer()
        if message:
            await friends.share(message, db, user)
    elif section == "settings":
        await settings.show_settings(event, user)


BUTTON_SECTIONS = {
    kbs.BTN_ADD: "add",
    kbs.BTN_WISH: "wish",
    kbs.BTN_MUST: "must",
    kbs.BTN_ARCHIVE: "archive",
    kbs.BTN_FRIENDS: "friends",
    kbs.BTN_SHARE: "share",
    kbs.BTN_SETTINGS: "settings",
}
COMMAND_SECTIONS = {
    "add": "add",
    "wishlist": "wish",
    "musthave": "must",
    "archive": "archive",
    "friends": "friends",
    "share": "share",
    "settings": "settings",
}


@router.message(F.text.in_(BUTTON_SECTIONS))
async def menu_button(message: Message, db: Database, user: User, state: FSMContext) -> None:
    await open_section(BUTTON_SECTIONS[message.text], message, db, user, state)


@router.message(Command(*COMMAND_SECTIONS))
async def menu_command(message: Message, db: Database, user: User, state: FSMContext) -> None:
    command = message.text.split()[0].lstrip("/").split("@")[0].lower()
    await open_section(COMMAND_SECTIONS[command], message, db, user, state)


@router.callback_query(F.data.startswith("menu:"))
async def menu_callback(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    await open_section(cb.data.split(":", 1)[1], cb, db, user, state)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Отменено.", reply_markup=kbs.main_menu())


@router.message(Command("help"))
async def cmd_help(message: Message, user: User) -> None:
    await message.answer(
        f"{HOWTO}\n\nТвой код друга: <code>{user.friend_code}</code>", reply_markup=kbs.main_menu()
    )


@fallback.callback_query()
async def stale_button(cb: CallbackQuery) -> None:
    await cb.answer("Эта кнопка уже не работает. Открой нужный раздел из меню.", show_alert=True)


@fallback.message()
async def unexpected(message: Message) -> None:
    await message.answer("Не получилось понять сообщение. Воспользуйся меню или /cancel, чтобы начать заново.",
                         reply_markup=kbs.main_menu())

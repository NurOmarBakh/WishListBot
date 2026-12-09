"""/start и знакомство: имя → ДР → валюта → код друга → меню."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, User
from bot.formatting import birthday_human
from bot.handlers import friends
from bot.parsing import parse_birthday, parse_friend_code
from bot.states import Onboarding

router = Router(name="start")

HOWTO = (
    "Как пользоваться:\n"
    "• <b>➕ Добавить</b> — или просто напиши название вещи.\n"
    "• После добавления можно пройти вопросы «нужно или хочется», а список выбираешь ты.\n"
    "• <b>💫 Wishlist</b> видят друзья, <b>✅ Must-have</b> — только ты.\n"
    "• <b>👥 Друзья</b> — твой код и wishlist друзей.\n"
    "• <b>📤 Поделиться</b> — сообщение со списком, которое можно переслать в любой чат."
)


def build_router() -> Router:
    return router


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    db: Database,
    state: FSMContext,
    bot: Bot,
    user: User | None = None,
) -> None:
    code = parse_friend_code(command.args or "")
    if user is not None:
        await state.clear()
        if code:
            await friends.add_by_code(message, bot, db, user, code)
            return
        await message.answer(
            f"С возвращением, {user.name}! 👋", reply_markup=kbs.main_menu()
        )
        return
    await state.clear()
    await state.set_state(Onboarding.name)
    await state.update_data(pending_code=code)
    first = message.from_user.first_name if message.from_user else None
    await message.answer(
        "Привет! Я помогу понять, что действительно <b>нужно</b>, а что просто <b>хочется</b>, "
        "и вести два списка: Must-have и Wishlist. Друзья увидят твой wishlist "
        "и получат напоминание перед твоим днём рождения.\n\n"
        "Как тебя зовут? Так тебя увидят друзья.",
        reply_markup=kbs.name_choice(first),
    )


async def _ask_birthday(target: Message, state: FSMContext) -> None:
    await state.set_state(Onboarding.birthday)
    await target.answer(
        "Когда у тебя день рождения? Напиши в формате <b>ДД.ММ</b>, год можно не указывать.\n"
        "За несколько дней до него друзья получат напоминание с твоим wishlist.",
        reply_markup=kbs.skip("ob:bday:skip"),
    )


@router.callback_query(Onboarding.name, F.data == "ob:name")
async def keep_tg_name(cb: CallbackQuery, state: FSMContext) -> None:
    await cb.answer()
    name = (cb.from_user.first_name or "Друг")[:40]
    await state.update_data(name=name)
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=None)
        await _ask_birthday(cb.message, state)


@router.message(Onboarding.name, F.text)
async def typed_name(message: Message, state: FSMContext) -> None:
    name = message.text.strip()[:40]
    if not name or name.startswith("/"):
        await message.answer("Напиши имя текстом.")
        return
    await state.update_data(name=name)
    await _ask_birthday(message, state)


async def _ask_currency(target: Message, state: FSMContext) -> None:
    await state.set_state(Onboarding.currency)
    await target.answer(
        "В какой валюте будут цены?", reply_markup=kbs.currency_choice("ob:cur", with_skip=True)
    )


@router.callback_query(Onboarding.birthday, F.data == "ob:bday:skip")
async def skip_birthday(cb: CallbackQuery, state: FSMContext) -> None:
    await cb.answer()
    await state.update_data(birthday=None)
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=None)
        await _ask_currency(cb.message, state)


@router.message(Onboarding.birthday, F.text)
async def typed_birthday(message: Message, state: FSMContext) -> None:
    birthday = parse_birthday(message.text)
    if birthday is None:
        await message.answer("Не получилось разобрать дату. Пример: <b>25.11</b> или <b>25.11.2001</b>.")
        return
    await state.update_data(birthday=birthday)
    await message.answer(f"День рождения: {birthday_human(birthday)} 🎂")
    await _ask_currency(message, state)


@router.callback_query(Onboarding.currency, F.data.startswith("ob:cur:"))
async def pick_currency(
    cb: CallbackQuery, db: Database, state: FSMContext, bot: Bot, default_currency: str
) -> None:
    await cb.answer()
    choice = cb.data.split(":")[2]
    currency = default_currency if choice == "skip" else choice
    data = await state.get_data()
    user = await db.get_user(cb.from_user.id)
    if user is None:
        user = await db.create_user(
            cb.from_user.id, data.get("name") or "Друг", currency, data.get("birthday")
        )
    if cb.message is None:
        return
    await cb.message.edit_reply_markup(reply_markup=None)
    if data.get("pending_code"):
        await _finish(cb.message, state, user)
        await friends.add_by_code(cb.message, bot, db, user, data["pending_code"])
        return
    await state.set_state(Onboarding.friend_code)
    await cb.message.answer(
        "Есть код друга? Пришли его, например <code>WISH-7F3K</code>, и вы сразу станете друзьями.\n"
        "Можно пропустить и добавить друзей позже.",
        reply_markup=kbs.skip("ob:friend:skip"),
    )


@router.callback_query(Onboarding.friend_code, F.data == "ob:friend:skip")
async def skip_friend(cb: CallbackQuery, db: Database, state: FSMContext) -> None:
    await cb.answer()
    user = await db.get_user(cb.from_user.id)
    if cb.message and user:
        await cb.message.edit_reply_markup(reply_markup=None)
        await _finish(cb.message, state, user)


@router.message(Onboarding.friend_code, F.text)
async def typed_friend_code(message: Message, db: Database, state: FSMContext, bot: Bot) -> None:
    user = await db.get_user(message.from_user.id)
    code = parse_friend_code(message.text)
    if user is None:
        return
    if code is None:
        await message.answer(
            "Это не похоже на код. Он выглядит так: <code>WISH-7F3K</code>.",
            reply_markup=kbs.skip("ob:friend:skip"),
        )
        return
    if await db.get_user_by_code(code) is None:
        await message.answer(
            "Такого кода нет. Проверь и пришли ещё раз.", reply_markup=kbs.skip("ob:friend:skip")
        )
        return
    await _finish(message, state, user)
    await friends.add_by_code(message, bot, db, user, code)


async def _finish(target: Message, state: FSMContext, user: User) -> None:
    await state.clear()
    await target.answer(
        f"Готово, {user.name}! 🎉\nТвой код друга: <code>{user.friend_code}</code>\n\n{HOWTO}",
        reply_markup=kbs.main_menu(),
    )

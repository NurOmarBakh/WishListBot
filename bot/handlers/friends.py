"""Друзья по кодам, их wishlist, подписка на новые вещи и «Поделиться»."""
from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, Item, User
from bot.formatting import birthday_human, friend_wishlist_text, item_line, share_text
from bot.handlers.common import cb_int, respond
from bot.parsing import parse_friend_code
from bot.states import Friends

log = logging.getLogger(__name__)
router = Router(name="friends")


def build_router() -> Router:
    return router


async def safe_send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    try:
        await bot.send_message(chat_id, text, **kwargs)
        return True
    except (TelegramForbiddenError, TelegramBadRequest) as exc:
        log.warning("Сообщение для %s не доставлено: %s", chat_id, exc)
        return False


async def add_by_code(target: Message, bot: Bot, db: Database, user: User, code: str) -> bool:
    """Подружить user с владельцем кода и показать его wishlist."""
    other = await db.get_user_by_code(code)
    if other is None:
        await target.answer("Такого кода нет. Проверь и пришли ещё раз.")
        return False
    if other.id == user.id:
        await target.answer("Это твой собственный код 🙂 Отправь его друзьям, чтобы они добавили тебя.")
        return False
    is_new = await db.add_friend(user.id, other.id)
    if is_new:
        await target.answer(f"Теперь вы друзья с <b>{escape(other.name)}</b> 🤝")
        await safe_send(
            bot,
            other.id,
            f"🤝 <b>{escape(user.name)}</b> теперь у тебя в друзьях. "
            "Посмотреть wishlist: 👥 Друзья.",
        )
    else:
        await target.answer(f"Вы уже друзья с <b>{escape(other.name)}</b>.")
    await show_friend(target, db, user, other.id)
    return True


async def show_friends(event: Message | CallbackQuery, db: Database, user: User) -> None:
    friends = await db.list_friends(user.id)
    me = await bot_username(event)
    link = f"\nИли ссылка: https://t.me/{me}?start={user.friend_code}" if me else ""
    lines = [
        "👥 <b>Друзья</b>",
        f"\nТвой код: <code>{user.friend_code}</code>{link}",
        "Отправь код другу: он введёт его в боте, и вы увидите wishlist друг друга.",
    ]
    if friends:
        lines.append("\n" + "\n".join(
            f"• {escape(f.name)} — 🎂 {birthday_human(f.birthday)}" + (" 🔔" if sub else "")
            for f, sub in friends
        ))
        lines.append("\n🔔 — включена подписка на новые вещи. Нажми на имя, чтобы открыть wishlist.")
    else:
        lines.append("\nПока никого нет.")
    await respond(event, "\n".join(lines), kbs.friends_keyboard(friends))


async def bot_username(event: Message | CallbackQuery) -> str | None:
    bot = event.bot
    if bot is None:
        return None
    try:
        return (await bot.me()).username
    except Exception:  # в тестах и при сбоях сети ссылка просто не показывается
        return None


async def show_friend(
    event: Message | CallbackQuery, db: Database, user: User, friend_id: int
) -> None:
    friend = await db.get_user(friend_id)
    if friend is None or not await db.are_friends(user.id, friend_id):
        await respond(event, "Этого человека нет у тебя в друзьях.")
        return
    items = await db.list_items(friend_id, "wish")
    subscribed = await db.is_subscribed(user.id, friend_id)
    await respond(
        event, friend_wishlist_text(friend, items), kbs.friend_keyboard(friend, subscribed, items)
    )


@router.callback_query(F.data.startswith("f:open:"))
async def open_friend(cb: CallbackQuery, db: Database, user: User) -> None:
    await show_friend(cb, db, user, cb_int(cb))


@router.callback_query(F.data.startswith("f:photo:"))
async def friend_photo(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await db.get_item(cb_int(cb))
    if item is None or not item.photo_id or item.list != "wish" or item.status != "active" or (
        item.user_id != user.id and not await db.are_friends(user.id, item.user_id)
    ):
        await cb.answer("Фото недоступно", show_alert=True)
        return
    await cb.answer()
    owner = await db.get_user(item.user_id)
    if cb.message and owner:
        await cb.message.answer_photo(item.photo_id, caption=item_line(item, owner.currency))


@router.callback_query(F.data.startswith("f:sub:"))
async def toggle_subscription(cb: CallbackQuery, db: Database, user: User) -> None:
    friend_id = cb_int(cb)
    if not await db.are_friends(user.id, friend_id):
        await cb.answer("Этого человека нет в друзьях", show_alert=True)
        return
    value = not await db.is_subscribed(user.id, friend_id)
    await db.set_subscribed(user.id, friend_id, value)
    await cb.answer(
        "Подписка включена: новые вещи будут приходить сюда" if value else "Подписка выключена"
    )
    await show_friend(cb, db, user, friend_id)


@router.callback_query(F.data.startswith("f:del:"))
async def ask_unfriend(cb: CallbackQuery, db: Database) -> None:
    friend = await db.get_user(cb_int(cb))
    name = escape(friend.name) if friend else "друга"
    await respond(cb, f"Удалить <b>{name}</b> из друзей? Вы перестанете видеть wishlist друг друга.",
                  kbs.confirm_unfriend(cb_int(cb)))


@router.callback_query(F.data.startswith("f:delok:"))
async def unfriend(cb: CallbackQuery, db: Database, user: User) -> None:
    await db.remove_friend(user.id, cb_int(cb))
    await cb.answer("Удалено")
    await show_friends(cb, db, user)


@router.callback_query(F.data == "f:newcode")
async def new_code(cb: CallbackQuery, db: Database, user: User) -> None:
    code = await db.regenerate_code(user.id)
    await cb.answer(f"Новый код: {code}. Старый больше не работает.", show_alert=True)
    user = await db.get_user(user.id)
    await show_friends(cb, db, user)


@router.callback_query(F.data == "f:add")
async def ask_code(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Friends.code)
    await cb.answer()
    if cb.message:
        await cb.message.answer("Пришли код друга, например <code>WISH-7F3K</code>.")


@router.message(Friends.code, F.text)
async def typed_code(message: Message, db: Database, user: User, state: FSMContext, bot: Bot) -> None:
    code = parse_friend_code(message.text)
    if code is None:
        await message.answer("Это не похоже на код. Он выглядит так: <code>WISH-7F3K</code>.")
        return
    if await add_by_code(message, bot, db, user, code):
        await state.clear()


async def share(message: Message, db: Database, user: User) -> None:
    items = await db.list_items(user.id, "wish")
    me = await bot_username(message)
    await message.answer(
        "Перешли сообщение ниже в любой чат 👇"
    )
    await message.answer(
        share_text(user, items),
        reply_markup=kbs.share_keyboard(me, user.friend_code) if me else None,
    )


async def notify_subscribers(bot: Bot, db: Database, owner: User, item: Item) -> int:
    sent = 0
    text = f"🔔 У <b>{escape(owner.name)}</b> в wishlist новая вещь:\n{item_line(item, owner.currency)}"
    for subscriber_id in await db.subscribers_of(owner.id):
        if await safe_send(bot, subscriber_id, text):
            sent += 1
    return sent

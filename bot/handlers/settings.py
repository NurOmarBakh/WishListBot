"""Настройки профиля и вопросов «нужно или хочется»."""
from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, Question, User
from bot.formatting import (
    MAX_REMIND_DAYS,
    WORK_DAYS_PER_MONTH,
    birthday_human,
    income_human,
    profile_text,
    remind_human,
    salary_cost,
    work_hours,
)
from bot.handlers.common import cb_int, respond
from bot.parsing import parse_birthday, parse_price
from bot.states import Settings

router = Router(name="settings")

PROMPTS = {
    "name": "Как тебя зовут?",
    "birthday": "Дата рождения в формате <b>ДД.ММ</b> (год можно не писать). «-» — убрать.",
    "monthly_salary": (
        "Какая у тебя зарплата в месяц (на руки)? Например: <b>400 000</b> или <b>400к</b>.\n"
        "Бот будет показывать, сколько рабочих дней стоит вещь и какая это доля зарплаты "
        f"(считаю {WORK_DAYS_PER_MONTH} рабочий день в месяце)."
    ),
    "hourly_rate": (
        "Сколько ты зарабатываешь в час? Например: <b>3000</b>.\n"
        "Бот будет показывать, сколько часов работы стоит вещь."
    ),
}
# Доход — что-то одно: зарплата или ставка. Новое значение сбрасывает другое.
INCOME_FIELDS = ("monthly_salary", "hourly_rate")


def build_router() -> Router:
    return router


async def show_settings(
    event: Message | CallbackQuery, user: User, answer_callback: bool = True
) -> None:
    await respond(event, profile_text(user), kbs.settings_keyboard(),
                  answer_callback=answer_callback)


@router.callback_query(F.data.in_({"s:name", "s:birthday", "s:monthly_salary", "s:hourly_rate"}))
async def ask_value(cb: CallbackQuery, state: FSMContext) -> None:
    field = cb.data.split(":")[1]
    await state.set_state(Settings.value)
    await state.update_data(field=field)
    back = "s:income" if field in INCOME_FIELDS else "menu:settings"
    await respond(cb, PROMPTS[field], kbs.kb([kbs.btn("« Отмена", back)]))


@router.callback_query(F.data == "s:income")
async def show_income(cb: CallbackQuery, user: User, state: FSMContext) -> None:
    await state.clear()
    example = (
        f"Пример: вещь за 50 000 при зарплате 400 000 — "
        f"«{salary_cost(50000, 400000)}»; при ставке 2 000/ч — «{work_hours(50000, 2000)}»."
    )
    await respond(
        cb,
        "💼 <b>Доход</b>\n\n"
        f"Сейчас: <b>{income_human(user)}</b>.\n\n"
        "Нужен для вопроса «Сколько мне работать, чтобы за неё заплатить?» и карточек вещей: "
        "бот переводит цену во время работы. Укажи что-то одно — зарплату или ставку. "
        "Друзья это не видят.\n\n"
        f"<i>{example}</i>",
        kbs.income_choice(bool(user.monthly_salary or user.hourly_rate)),
    )


@router.callback_query(F.data == "s:income:clear")
async def clear_income(cb: CallbackQuery, db: Database, user: User) -> None:
    await db.update_user(user.id, monthly_salary=None, hourly_rate=None)
    await cb.answer("Доход убран")
    await show_settings(cb, await db.get_user(user.id), answer_callback=False)


@router.message(Settings.value, F.text)
async def typed_value(message: Message, db: Database, user: User, state: FSMContext) -> None:
    field = (await state.get_data()).get("field")
    text = message.text.strip()
    clear = text == "-"
    if field == "name":
        if clear or not text:
            await message.answer("Имя не может быть пустым.")
            return
        await db.update_user(user.id, name=text[:40])
    elif field == "birthday":
        value = None if clear else parse_birthday(text)
        if value is None and not clear:
            await message.answer("Не получилось разобрать дату. Пример: <b>25.11</b>.")
            return
        await db.update_user(user.id, birthday=value)
        if value:
            await message.answer(f"День рождения: {birthday_human(value)} 🎂")
    elif field in INCOME_FIELDS:
        value = None if clear else parse_price(text)
        if value is None and not clear:
            example = "400 000" if field == "monthly_salary" else "3000"
            await message.answer(f"Напиши число, например <b>{example}</b>.")
            return
        other = "hourly_rate" if field == "monthly_salary" else "monthly_salary"
        await db.update_user(user.id, **{field: value, other: None})
    elif field == "remind":
        if not text.isdigit() or int(text) > MAX_REMIND_DAYS:
            await message.answer(f"Напиши целое число от 0 до {MAX_REMIND_DAYS}, например <b>14</b>.")
            return
        await db.update_user(user.id, remind_days_before=int(text))
        await message.answer(f"Напоминание {remind_human(int(text))} ✅")
    await state.clear()
    await show_settings(message, await db.get_user(user.id))


@router.callback_query(F.data == "s:currency")
async def ask_currency(cb: CallbackQuery) -> None:
    await respond(
        cb,
        "Выбери валюту. Уже записанные цены не пересчитываются — меняется только значок.",
        kbs.currency_choice("s:cur", with_skip=False),
    )


@router.callback_query(F.data.startswith("s:cur:"))
async def set_currency(cb: CallbackQuery, db: Database, user: User) -> None:
    await db.update_user(user.id, currency=cb.data.split(":")[2])
    await show_settings(cb, await db.get_user(user.id))


@router.callback_query(F.data == "s:remind")
async def ask_remind(cb: CallbackQuery, user: User, state: FSMContext) -> None:
    await state.clear()
    await respond(
        cb,
        "Когда напоминать о дне рождения друзей?\n"
        f"Сейчас: <b>{remind_human(user.remind_days_before)}</b>.",
        kbs.remind_choice(),
    )


@router.callback_query(F.data.regexp(r"^s:remind:\d+$"))
async def set_remind(cb: CallbackQuery, db: Database, user: User) -> None:
    days = cb_int(cb)
    await db.update_user(user.id, remind_days_before=days)
    await cb.answer(f"Напоминание {remind_human(days)}")
    await show_settings(cb, await db.get_user(user.id), answer_callback=False)


@router.callback_query(F.data == "s:remind:custom")
async def ask_custom_remind(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Settings.value)
    await state.update_data(field="remind")
    await respond(
        cb,
        f"За сколько дней до дня рождения напоминать? Напиши число от 0 до {MAX_REMIND_DAYS}.\n"
        "<i>0 — в сам день.</i>",
        kbs.kb([kbs.btn("« Отмена", "s:remind")]),
    )


# ---------- вопросы ----------

async def show_questions(event: Message | CallbackQuery, db: Database, user: User) -> None:
    questions = await db.list_questions(user.id)
    enabled = sum(q.enabled for q in questions)
    text = (
        "📝 <b>Вопросы «нужно или хочется»</b>\n\n"
        f"Включено {enabled} из {len(questions)}. Их бот задаёт, когда ты выбираешь "
        "«Пройти вопросы». Нажми на вопрос, чтобы выключить, изменить или поднять выше."
    )
    await respond(event, text, kbs.questions_keyboard(questions))


async def _own_question(cb: CallbackQuery, db: Database, user: User) -> Question | None:
    q = await db.get_question(cb_int(cb))
    if q is None or q.user_id != user.id:
        await cb.answer("Вопрос не найден", show_alert=True)
        return None
    return q


async def _show_question(cb: CallbackQuery, q: Question) -> None:
    text = (
        f"<b>{escape(q.text)}</b>\n\n"
        f"✅ За покупку: {escape(q.buy_answer)}\n"
        f"⛔️ Против: {escape(q.dont_answer)}\n"
        f"Статус: {'включён' if q.enabled else 'выключен'}"
    )
    await respond(cb, text, kbs.question_card(q))


@router.callback_query(F.data == "qs:list")
async def list_questions(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    await state.clear()
    await show_questions(cb, db, user)


@router.callback_query(F.data.startswith("qs:open:"))
async def open_question(cb: CallbackQuery, db: Database, user: User) -> None:
    q = await _own_question(cb, db, user)
    if q:
        await _show_question(cb, q)


@router.callback_query(F.data.startswith("qs:toggle:"))
async def toggle_question(cb: CallbackQuery, db: Database, user: User) -> None:
    q = await _own_question(cb, db, user)
    if q:
        await db.update_question(q.id, enabled=int(not q.enabled))
        await _show_question(cb, await db.get_question(q.id))


@router.callback_query(F.data.startswith("qs:up:"))
async def question_up(cb: CallbackQuery, db: Database, user: User) -> None:
    q = await _own_question(cb, db, user)
    if q:
        await db.move_question_up(q.id)
        await cb.answer("Поднят выше")
        await show_questions(cb, db, user)


@router.callback_query(F.data.startswith("qs:del:"))
async def delete_question(cb: CallbackQuery, db: Database, user: User) -> None:
    q = await _own_question(cb, db, user)
    if q:
        await db.delete_question(q.id)
        await cb.answer("Удалён")
        await show_questions(cb, db, user)


@router.callback_query(F.data.startswith("qs:edit:"))
async def ask_question_text(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    q = await _own_question(cb, db, user)
    if q:
        await state.set_state(Settings.edit_question)
        await state.update_data(question_id=q.id)
        await respond(cb, "Напиши новый текст вопроса.",
                      kbs.kb([kbs.btn("« Отмена", f"qs:open:{q.id}")]))


@router.message(Settings.edit_question, F.text)
async def typed_question_text(message: Message, db: Database, user: User, state: FSMContext) -> None:
    q = await db.get_question((await state.get_data()).get("question_id", 0))
    await state.clear()
    if q and q.user_id == user.id:
        await db.update_question(q.id, text=message.text.strip()[:200])
    await show_questions(message, db, user)


@router.callback_query(F.data == "qs:add")
async def ask_new_question(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Settings.question_text)
    await respond(cb, "Напиши свой вопрос — такой, на который можно ответить «да» или «нет».",
                  kbs.kb([kbs.btn("« Отмена", "qs:list")]))


@router.message(Settings.question_text, F.text)
async def typed_new_question(message: Message, state: FSMContext) -> None:
    await state.update_data(new_question=message.text.strip()[:200])
    await message.answer("Какой ответ говорит «покупать»?", reply_markup=kbs.custom_question_polarity())


@router.callback_query(Settings.question_text, F.data.startswith("qs:pol:"))
async def save_new_question(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    text = (await state.get_data()).get("new_question")
    await state.clear()
    if text:
        yes_buys = cb.data.endswith(":yes")
        await db.add_question(user.id, text, "Да" if yes_buys else "Нет", "Нет" if yes_buys else "Да")
        await cb.answer("Вопрос добавлен")
    await show_questions(cb, db, user)


@router.callback_query(F.data == "qs:reset")
async def ask_reset(cb: CallbackQuery) -> None:
    await respond(cb, "Вернуть 14 стандартных вопросов? Свои вопросы и изменения пропадут.",
                  kbs.confirm_reset())


@router.callback_query(F.data == "qs:resetok")
async def reset(cb: CallbackQuery, db: Database, user: User) -> None:
    await db.reset_questions(user.id)
    await cb.answer("Вопросы сброшены")
    await show_questions(cb, db, user)

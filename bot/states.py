from aiogram.fsm.state import State, StatesGroup


class Onboarding(StatesGroup):
    name = State()
    birthday = State()
    currency = State()
    friend_code = State()


class AddItem(StatesGroup):
    title = State()
    price = State()
    draft = State()  # карточка черновика с кнопками
    url = State()
    photo = State()
    category = State()
    quiz = State()
    result = State()


class EditItem(StatesGroup):
    value = State()


class Friends(StatesGroup):
    code = State()


class Settings(StatesGroup):
    value = State()
    question_text = State()
    edit_question = State()

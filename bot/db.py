from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from bot.parsing import CODE_ALPHABET
from bot.questions import DEFAULT_QUESTIONS, RENAMED_QUESTIONS

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    birthday TEXT,
    currency TEXT NOT NULL,
    friend_code TEXT NOT NULL UNIQUE,
    hourly_rate REAL,
    -- зарплата в месяц; используется вместо hourly_rate, если указана
    monthly_salary REAL,
    remind_days_before INTEGER NOT NULL DEFAULT 7,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS friends (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    friend_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    -- 1: user_id получает сообщения о новых вещах в wishlist friend_id
    subscribed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, friend_id)
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    price REAL,
    url TEXT,
    photo_id TEXT,
    category TEXT,
    priority INTEGER NOT NULL DEFAULT 2,
    list TEXT NOT NULL CHECK (list IN ('wish', 'must')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'bought', 'gifted')),
    created_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    buy_answer TEXT NOT NULL,
    dont_answer TEXT NOT NULL,
    kind TEXT,
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS answers (
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    -- без внешнего ключа: удаление или сброс вопросов не стирает историю ответов
    question_id INTEGER NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('buy', 'dont')),
    PRIMARY KEY (item_id, question_id)
);
-- Кому и о каком дне рождения уже напомнили: чтобы не слать повторно после перезапуска.
CREATE TABLE IF NOT EXISTS birthday_notices (
    birthday_user_id INTEGER NOT NULL,
    friend_id INTEGER NOT NULL,
    occurrence TEXT NOT NULL,
    PRIMARY KEY (birthday_user_id, friend_id, occurrence)
);
CREATE INDEX IF NOT EXISTS idx_items_user ON items(user_id, status, list);
CREATE INDEX IF NOT EXISTS idx_questions_user ON questions(user_id, position);
"""

USER_FIELDS = {
    "name", "birthday", "currency", "hourly_rate", "monthly_salary", "remind_days_before",
}
ITEM_FIELDS = {"title", "price", "url", "photo_id", "category", "priority", "list"}
QUESTION_FIELDS = {"text", "buy_answer", "dont_answer", "enabled"}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_friend_code() -> str:
    return "WISH-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))


@dataclass
class User:
    id: int
    name: str
    birthday: str | None
    currency: str
    friend_code: str
    hourly_rate: float | None
    remind_days_before: int
    monthly_salary: float | None = None


@dataclass
class Item:
    id: int
    user_id: int
    title: str
    price: float | None
    url: str | None
    photo_id: str | None
    category: str | None
    priority: int
    list: str
    status: str
    created_at: str
    closed_at: str | None


@dataclass
class Question:
    id: int
    user_id: int
    position: int
    text: str
    buy_answer: str
    dont_answer: str
    kind: str | None
    enabled: bool


def _user(row) -> User:
    return User(
        id=row["id"],
        name=row["name"],
        birthday=row["birthday"],
        currency=row["currency"],
        friend_code=row["friend_code"],
        hourly_rate=row["hourly_rate"],
        remind_days_before=row["remind_days_before"],
        monthly_salary=row["monthly_salary"],
    )


def _item(row) -> Item:
    return Item(**{k: row[k] for k in row.keys()})


def _question(row) -> Question:
    data = {k: row[k] for k in row.keys()}
    data["enabled"] = bool(data["enabled"])
    return Question(**data)


class Database:
    def __init__(self, path: str):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.executescript(SCHEMA)
        await self._add_missing_columns()
        await self._migrate_question_texts()
        await self._conn.commit()

    async def _add_missing_columns(self) -> None:
        # Базы, созданные до появления колонки, получают её при запуске.
        async with self.conn.execute("PRAGMA table_info(users)") as cur:
            columns = {row["name"] for row in await cur.fetchall()}
        if "monthly_salary" not in columns:
            await self.conn.execute("ALTER TABLE users ADD COLUMN monthly_salary REAL")

    async def _migrate_question_texts(self) -> None:
        # Только нетронутые стандартные вопросы: «Нет» за покупку → «Да» за покупку.
        # Вердикты buy/dont в answers не меняются по смыслу, история остаётся верной.
        await self.conn.executemany(
            "UPDATE questions SET text = ?, buy_answer = 'Да', dont_answer = 'Нет'"
            " WHERE text = ? AND buy_answer = 'Нет' AND dont_answer = 'Да'",
            [(new, old) for old, new in RENAMED_QUESTIONS],
        )

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        assert self._conn is not None, "Database.connect() не вызван"
        return self._conn

    async def _one(self, sql: str, params=()):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def _all(self, sql: str, params=()):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchall()

    # ---------- пользователи ----------

    async def create_user(
        self, user_id: int, name: str, currency: str, birthday: str | None = None
    ) -> User:
        for _ in range(20):
            code = new_friend_code()
            if await self._one("SELECT 1 FROM users WHERE friend_code = ?", (code,)) is None:
                break
        await self.conn.execute(
            "INSERT INTO users (id, name, birthday, currency, friend_code, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, name, birthday, currency, code, _now()),
        )
        await self._seed_questions(user_id)
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    async def _seed_questions(self, user_id: int) -> None:
        await self.conn.executemany(
            "INSERT INTO questions (user_id, position, text, buy_answer, dont_answer, kind)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (user_id, pos, text, buy, dont, kind)
                for pos, (text, buy, dont, kind) in enumerate(DEFAULT_QUESTIONS, start=1)
            ],
        )

    async def get_user(self, user_id: int) -> User | None:
        row = await self._one("SELECT * FROM users WHERE id = ?", (user_id,))
        return _user(row) if row else None

    async def get_user_by_code(self, code: str) -> User | None:
        row = await self._one("SELECT * FROM users WHERE friend_code = ?", (code.upper(),))
        return _user(row) if row else None

    async def update_user(self, user_id: int, **fields) -> None:
        bad = set(fields) - USER_FIELDS
        if bad:
            raise ValueError(f"Нельзя менять поля: {bad}")
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.conn.execute(
            f"UPDATE users SET {cols} WHERE id = ?", (*fields.values(), user_id)
        )
        await self.conn.commit()

    async def regenerate_code(self, user_id: int) -> str:
        while True:
            code = new_friend_code()
            if await self._one("SELECT 1 FROM users WHERE friend_code = ?", (code,)) is None:
                break
        await self.conn.execute("UPDATE users SET friend_code = ? WHERE id = ?", (code, user_id))
        await self.conn.commit()
        return code

    async def users_with_birthday(self) -> list[User]:
        rows = await self._all("SELECT * FROM users WHERE birthday IS NOT NULL")
        return [_user(r) for r in rows]

    # ---------- друзья ----------

    async def add_friend(self, user_id: int, friend_id: int) -> bool:
        """Взаимная дружба. True, если её раньше не было."""
        if user_id == friend_id:
            raise ValueError("Нельзя добавить самого себя")
        existed = await self.are_friends(user_id, friend_id)
        now = _now()
        await self.conn.executemany(
            "INSERT OR IGNORE INTO friends (user_id, friend_id, created_at) VALUES (?, ?, ?)",
            [(user_id, friend_id, now), (friend_id, user_id, now)],
        )
        await self.conn.commit()
        return not existed

    async def remove_friend(self, user_id: int, friend_id: int) -> None:
        await self.conn.execute(
            "DELETE FROM friends WHERE (user_id = ? AND friend_id = ?)"
            " OR (user_id = ? AND friend_id = ?)",
            (user_id, friend_id, friend_id, user_id),
        )
        await self.conn.commit()

    async def are_friends(self, user_id: int, friend_id: int) -> bool:
        row = await self._one(
            "SELECT 1 FROM friends WHERE user_id = ? AND friend_id = ?", (user_id, friend_id)
        )
        return row is not None

    async def list_friends(self, user_id: int) -> list[tuple[User, bool]]:
        """Друзья пользователя и подписан ли он на их wishlist."""
        rows = await self._all(
            "SELECT u.*, f.subscribed FROM friends f JOIN users u ON u.id = f.friend_id"
            " WHERE f.user_id = ? ORDER BY u.name COLLATE NOCASE",
            (user_id,),
        )
        return [(_user(r), bool(r["subscribed"])) for r in rows]

    async def is_subscribed(self, user_id: int, friend_id: int) -> bool:
        row = await self._one(
            "SELECT subscribed FROM friends WHERE user_id = ? AND friend_id = ?",
            (user_id, friend_id),
        )
        return bool(row and row["subscribed"])

    async def set_subscribed(self, user_id: int, friend_id: int, value: bool) -> None:
        await self.conn.execute(
            "UPDATE friends SET subscribed = ? WHERE user_id = ? AND friend_id = ?",
            (int(value), user_id, friend_id),
        )
        await self.conn.commit()

    async def subscribers_of(self, owner_id: int) -> list[int]:
        rows = await self._all(
            "SELECT user_id FROM friends WHERE friend_id = ? AND subscribed = 1", (owner_id,)
        )
        return [r["user_id"] for r in rows]

    async def friends_of(self, user_id: int) -> list[User]:
        """Те, у кого user_id в друзьях (с их настройками напоминаний)."""
        rows = await self._all(
            "SELECT u.* FROM friends f JOIN users u ON u.id = f.user_id WHERE f.friend_id = ?",
            (user_id,),
        )
        return [_user(r) for r in rows]

    # ---------- вещи ----------

    async def add_item(
        self,
        user_id: int,
        list_name: str,
        title: str,
        price: float | None = None,
        url: str | None = None,
        photo_id: str | None = None,
        category: str | None = None,
        priority: int = 2,
        answers: dict[int, str] | None = None,
    ) -> int:
        cur = await self.conn.execute(
            "INSERT INTO items (user_id, title, price, url, photo_id, category, priority,"
            " list, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, title, price, url, photo_id, category, priority, list_name, _now()),
        )
        item_id = cur.lastrowid
        if answers:
            await self.conn.executemany(
                "INSERT INTO answers (item_id, question_id, verdict) VALUES (?, ?, ?)",
                [(item_id, int(qid), verdict) for qid, verdict in answers.items()],
            )
        await self.conn.commit()
        return item_id

    async def get_item(self, item_id: int) -> Item | None:
        row = await self._one("SELECT * FROM items WHERE id = ?", (item_id,))
        return _item(row) if row else None

    async def list_items(self, user_id: int, list_name: str) -> list[Item]:
        rows = await self._all(
            "SELECT * FROM items WHERE user_id = ? AND list = ? AND status = 'active'"
            " ORDER BY priority, created_at",
            (user_id, list_name),
        )
        return [_item(r) for r in rows]

    async def archive_items(self, user_id: int) -> list[Item]:
        rows = await self._all(
            "SELECT * FROM items WHERE user_id = ? AND status != 'active'"
            " ORDER BY closed_at DESC",
            (user_id,),
        )
        return [_item(r) for r in rows]

    async def update_item(self, item_id: int, **fields) -> None:
        bad = set(fields) - ITEM_FIELDS
        if bad:
            raise ValueError(f"Нельзя менять поля: {bad}")
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.conn.execute(
            f"UPDATE items SET {cols} WHERE id = ?", (*fields.values(), item_id)
        )
        await self.conn.commit()

    async def close_item(self, item_id: int, status: str) -> None:
        if status not in ("bought", "gifted"):
            raise ValueError(status)
        await self.conn.execute(
            "UPDATE items SET status = ?, closed_at = ? WHERE id = ?", (status, _now(), item_id)
        )
        await self.conn.commit()

    async def restore_item(self, item_id: int) -> None:
        await self.conn.execute(
            "UPDATE items SET status = 'active', closed_at = NULL WHERE id = ?", (item_id,)
        )
        await self.conn.commit()

    async def delete_item(self, item_id: int) -> None:
        await self.conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        await self.conn.commit()

    async def answer_counts(self, item_id: int) -> tuple[int, int]:
        rows = await self._all(
            "SELECT verdict, COUNT(*) AS n FROM answers WHERE item_id = ? GROUP BY verdict",
            (item_id,),
        )
        counts = {r["verdict"]: r["n"] for r in rows}
        return counts.get("buy", 0), counts.get("dont", 0)

    # ---------- вопросы ----------

    async def list_questions(self, user_id: int, enabled_only: bool = False) -> list[Question]:
        sql = "SELECT * FROM questions WHERE user_id = ?"
        if enabled_only:
            sql += " AND enabled = 1"
        rows = await self._all(sql + " ORDER BY position, id", (user_id,))
        return [_question(r) for r in rows]

    async def get_question(self, question_id: int) -> Question | None:
        row = await self._one("SELECT * FROM questions WHERE id = ?", (question_id,))
        return _question(row) if row else None

    async def add_question(self, user_id: int, text: str, buy: str, dont: str) -> int:
        row = await self._one(
            "SELECT COALESCE(MAX(position), 0) + 1 AS p FROM questions WHERE user_id = ?",
            (user_id,),
        )
        cur = await self.conn.execute(
            "INSERT INTO questions (user_id, position, text, buy_answer, dont_answer)"
            " VALUES (?, ?, ?, ?, ?)",
            (user_id, row["p"], text, buy, dont),
        )
        await self.conn.commit()
        return cur.lastrowid

    async def update_question(self, question_id: int, **fields) -> None:
        bad = set(fields) - QUESTION_FIELDS
        if bad:
            raise ValueError(f"Нельзя менять поля: {bad}")
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.conn.execute(
            f"UPDATE questions SET {cols} WHERE id = ?", (*fields.values(), question_id)
        )
        await self.conn.commit()

    async def delete_question(self, question_id: int) -> None:
        await self.conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
        await self.conn.commit()

    async def move_question_up(self, question_id: int) -> None:
        questions = await self.list_questions(
            (await self.get_question(question_id)).user_id  # type: ignore[union-attr]
        )
        ids = [q.id for q in questions]
        i = ids.index(question_id)
        if i == 0:
            return
        ids[i - 1], ids[i] = ids[i], ids[i - 1]
        await self.conn.executemany(
            "UPDATE questions SET position = ? WHERE id = ?",
            [(pos, qid) for pos, qid in enumerate(ids, start=1)],
        )
        await self.conn.commit()

    async def reset_questions(self, user_id: int) -> None:
        await self.conn.execute("DELETE FROM questions WHERE user_id = ?", (user_id,))
        await self._seed_questions(user_id)
        await self.conn.commit()

    # ---------- напоминания о ДР ----------

    async def notice_sent(self, birthday_user_id: int, friend_id: int, occurrence: str) -> bool:
        row = await self._one(
            "SELECT 1 FROM birthday_notices"
            " WHERE birthday_user_id = ? AND friend_id = ? AND occurrence = ?",
            (birthday_user_id, friend_id, occurrence),
        )
        return row is not None

    async def mark_notice(self, birthday_user_id: int, friend_id: int, occurrence: str) -> None:
        await self.conn.execute(
            "INSERT OR IGNORE INTO birthday_notices (birthday_user_id, friend_id, occurrence)"
            " VALUES (?, ?, ?)",
            (birthday_user_id, friend_id, occurrence),
        )
        await self.conn.commit()

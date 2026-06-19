import sqlite3
import os
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(__file__), "palace.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id       INTEGER PRIMARY KEY,
                username      TEXT,
                first_name    TEXT,
                message_count INTEGER DEFAULT 0,
                exp           INTEGER DEFAULT 0,
                exclusive_rank TEXT DEFAULT NULL,
                created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


def register_message(user_id: int, username: str, first_name: str) -> dict:
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO users (user_id, username, first_name, message_count, exp)
            VALUES (?, ?, ?, 1, 1)
            ON CONFLICT(user_id) DO UPDATE SET
                username      = excluded.username,
                first_name    = excluded.first_name,
                message_count = message_count + 1,
                exp           = exp + 1,
                updated_at    = CURRENT_TIMESTAMP
        """, (user_id, username or "", first_name or ""))
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else {}


def get_user(user_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return dict(row) if row else None


def get_top_users(page: int = 1, per_page: int = 10) -> list[dict]:
    offset = (page - 1) * per_page
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT * FROM users
            WHERE exclusive_rank IS NULL
            ORDER BY message_count DESC
            LIMIT ? OFFSET ?
        """, (per_page, offset)).fetchall()
        return [dict(r) for r in rows]


def get_top_count() -> int:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE exclusive_rank IS NULL"
        ).fetchone()
        return row["cnt"] if row else 0


def get_exclusive_users() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT * FROM users
            WHERE exclusive_rank IS NOT NULL
            ORDER BY CASE exclusive_rank
                WHEN 'founder'      THEN 1
                WHEN 'admin'        THEN 2
                WHEN 'veterano'     THEN 3
                WHEN 'legend'       THEN 4
                WHEN 'femboy'       THEN 5
                WHEN 'femboy lover' THEN 6
                WHEN 'trans'        THEN 7
                WHEN 'alianza'      THEN 8
                ELSE 9
            END
        """).fetchall()
        return [dict(r) for r in rows]


def set_exclusive_rank(user_id: int, rank_key: str) -> int:
    with get_conn() as conn:
        conn.execute("""
            UPDATE users
            SET exclusive_rank = ?, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        """, (rank_key, user_id))
        return conn.execute("SELECT changes() AS c").fetchone()["c"]


def remove_exclusive_rank(user_id: int) -> int:
    with get_conn() as conn:
        conn.execute("""
            UPDATE users
            SET exclusive_rank = NULL, updated_at = CURRENT_TIMESTAMP
            WHERE user_id = ?
        """, (user_id,))
        return conn.execute("SELECT changes() AS c").fetchone()["c"]

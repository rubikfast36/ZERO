"""
ZERO v0.20 — Aurora
Database layer.

SQLite + PostgreSQL.
"""

import os
import sqlite3

from contextlib import contextmanager
from datetime import datetime, timezone

from flask import g


ROOT = os.path.dirname(os.path.abspath(__file__))

DATABASE_URL = os.environ.get(
    "DATABASE_URL", ""
).strip()

PG = DATABASE_URL.startswith(
    ("postgres://", "postgresql://")
)


def utc_now():
    return datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S")


def pick_db_path():
    env = (
        os.environ.get("ZERO_DB_PATH")
        or os.environ.get("NEXUS_DB_PATH")
        or ""
    ).strip()

    if env:
        path = os.path.abspath(env)

        os.makedirs(
            os.path.dirname(path),
            exist_ok=True,
        )

        return path

    for directory in (
        "/data",
        "/app/data",
        "/mnt/data",
    ):
        if (
            os.path.isdir(directory)
            and os.access(directory, os.W_OK)
        ):
            return os.path.join(
                directory,
                "nexus.db",
            )

    return os.path.join(ROOT, "nexus.db")


DB_PATH = None if PG else pick_db_path()


if PG:
    import psycopg2
    import psycopg2.extras

    DB_ERRORS = (
        psycopg2.IntegrityError,
    )

else:
    DB_ERRORS = (
        sqlite3.IntegrityError,
    )


class PGConn:
    def __init__(self):
        self.connection = psycopg2.connect(
            DATABASE_URL,
            connect_timeout=15,
            cursor_factory=(
                psycopg2.extras.RealDictCursor
            ),
        )

    def execute(self, sql, params=()):
        cursor = self.connection.cursor()

        cursor.execute(
            sql.replace("?", "%s"),
            tuple(params),
        )

        return cursor

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


def connect():
    if PG:
        return PGConn()

    connection = sqlite3.connect(
        DB_PATH,
        timeout=30,
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA foreign_keys=ON"
    )

    connection.execute(
        "PRAGMA busy_timeout=30000"
    )

    connection.execute(
        "PRAGMA synchronous=NORMAL"
    )

    return connection


def db():
    if "db" not in g:
        g.db = connect()

    return g.db


def close_db(error=None):
    connection = g.pop("db", None)

    if connection is not None:
        try:
            if error is not None:
                connection.rollback()
        finally:
            connection.close()


@contextmanager
def transaction():
    connection = db()

    try:
        yield connection

        connection.commit()

    except Exception:
        connection.rollback()
        raise


def one(sql, params=()):
    result = db().execute(
        sql,
        params,
    ).fetchone()

    return dict(result) if result else None


def many(sql, params=()):
    result = db().execute(
        sql,
        params,
    ).fetchall()

    return [
        dict(row)
        for row in result
    ]


def insert_id(sql, params=()):
    if PG:
        cursor = db().execute(
            sql + " RETURNING id",
            params,
        )

        return cursor.fetchone()["id"]

    cursor = db().execute(
        sql,
        params,
    )

    return cursor.lastrowid


def add_columns(connection, table, columns):
    if PG:
        for name, definition in columns.items():
            connection.execute(
                f"""
                ALTER TABLE {table}
                ADD COLUMN IF NOT EXISTS
                {name} {definition}
                """
            )

        return

    current = {
        row["name"]
        for row in connection.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
    }

    for name, definition in columns.items():
        if name not in current:
            connection.execute(
                f"""
                ALTER TABLE {table}
                ADD COLUMN {name} {definition}
                """
            )


def init_db():
    connection = connect()

    primary = (
        "SERIAL PRIMARY KEY"
        if PG
        else "INTEGER PRIMARY KEY AUTOINCREMENT"
    )

    timestamp = (
        "(to_char(now() AT TIME ZONE "
        "'UTC','YYYY-MM-DD HH24:MI:SS'))"
        if PG
        else "CURRENT_TIMESTAMP"
    )

    boolean = (
        "BOOLEAN NOT NULL DEFAULT TRUE"
        if PG
        else "INTEGER NOT NULL DEFAULT 1"
    )

    username_type = (
        "TEXT NOT NULL"
        if PG
        else "TEXT NOT NULL UNIQUE COLLATE NOCASE"
    )

    try:
        if PG:
            connection.execute(
                "SELECT pg_advisory_xact_lock(7342)"
            )
        else:
            connection.execute(
                "PRAGMA journal_mode=WAL"
            )

            connection.execute(
                "BEGIN IMMEDIATE"
            )

        # =====================================
        # Пользователи
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS users(
                id {primary},

                username {username_type},

                password_hash TEXT NOT NULL,

                token TEXT UNIQUE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        add_columns(
            connection,
            "users",
            {
                "display_name":
                    "TEXT NOT NULL DEFAULT ''",

                "status":
                    "TEXT NOT NULL DEFAULT ''",

                "bio":
                    "TEXT NOT NULL DEFAULT ''",

                "email":
                    "TEXT",

                "email_verified_at":
                    "TEXT",

                "online_text":
                    "TEXT NOT NULL DEFAULT ''",

                "offline_text":
                    "TEXT NOT NULL DEFAULT ''",

                "online_color":
                    "TEXT NOT NULL DEFAULT '#62dfa0'",

                "offline_color":
                    "TEXT NOT NULL DEFAULT '#a69bbd'",

                "show_custom_statuses":
                    boolean,

                "last_seen":
                    "TEXT",

                "avatar_data":
                    "TEXT NOT NULL DEFAULT ''",

                "cover_data":
                    "TEXT NOT NULL DEFAULT ''",

                "theme_data":
                    "TEXT NOT NULL DEFAULT ''",

                "typing_until":
                    "BIGINT NOT NULL DEFAULT 0",

                "avatar_ring_color":
                    "TEXT NOT NULL DEFAULT '#8064bd'",

                "avatar_ring_opacity":
                    "REAL NOT NULL DEFAULT 1",

                "avatar_ring_width":
                    "INTEGER NOT NULL DEFAULT 5",

                "animations_enabled":
                    boolean,

                "animations_config":
                    "TEXT NOT NULL DEFAULT '{}'",

                "receipt_read_color":
                    "TEXT NOT NULL DEFAULT '#c6a8ff'",

                # ZERO Aurora

                "profile_updated_at":
                    "TEXT",

                "theme_revision":
                    "BIGINT NOT NULL DEFAULT 0",

                "privacy_online":
                    boolean,

                "privacy_typing":
                    boolean,

                "privacy_receipts":
                    boolean,

                "notification_preview":
                    boolean,
            },
        )

        if PG:
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS
                users_username_ci
                ON users(LOWER(username))
                """
            )

        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS
            users_email_uq
            ON users(email)
            WHERE email IS NOT NULL
            """
        )

        # =====================================
        # Сообщения
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS messages(
                id {primary},

                sender_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                receiver_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                body TEXT NOT NULL,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        add_columns(
            connection,
            "messages",
            {
                "client_id":
                    "TEXT",

                "delivered_at":
                    "TEXT",

                "read_at":
                    "TEXT",

                "edited_at":
                    "TEXT",

                "reply_to":
                    """
                    INTEGER REFERENCES messages(id)
                    ON DELETE SET NULL
                    """,

                "forwarded_from":
                    """
                    INTEGER REFERENCES users(id)
                    ON DELETE SET NULL
                    """,
            },
        )

        # =====================================
        # Сессии
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS sessions(
                token TEXT PRIMARY KEY,

                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        add_columns(
            connection,
            "sessions",
            {
                "last_active":
                    "TEXT",

                "device_name":
                    "TEXT NOT NULL DEFAULT ''",
            },
        )

        # =====================================
        # Медиа
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS attachments(
                id {primary},

                message_id INTEGER NOT NULL
                    REFERENCES messages(id)
                    ON DELETE CASCADE,

                owner_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                filename TEXT NOT NULL,

                mime TEXT NOT NULL,

                size BIGINT NOT NULL,

                storage_name TEXT NOT NULL UNIQUE,

                kind TEXT NOT NULL,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        add_columns(
            connection,
            "attachments",
            {
                "duration":
                    "REAL",

                "width":
                    "INTEGER",

                "height":
                    "INTEGER",
            },
        )

        # =====================================
        # Блокировки
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS user_blocks(
                blocker_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                blocked_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp},

                PRIMARY KEY(
                    blocker_id,
                    blocked_id
                ),

                CHECK(blocker_id <> blocked_id)
            )
            """
        )

        # =====================================
        # Подтверждение почты
        # =====================================

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS email_codes(
                user_id INTEGER PRIMARY KEY
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                email TEXT NOT NULL,

                code_hash TEXT NOT NULL,

                attempts INTEGER NOT NULL DEFAULT 0,

                sent_at BIGINT NOT NULL,

                expires_at BIGINT NOT NULL
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS signups(
                email TEXT PRIMARY KEY,

                username TEXT NOT NULL,

                password_hash TEXT NOT NULL,

                code_hash TEXT NOT NULL,

                attempts INTEGER NOT NULL DEFAULT 0,

                sent_at BIGINT NOT NULL,

                expires_at BIGINT NOT NULL
            )
            """
        )

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS password_resets(
                id {primary},

                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                token_hash TEXT NOT NULL UNIQUE,

                created_at BIGINT NOT NULL,

                expires_at BIGINT NOT NULL,

                used_at BIGINT
            )
            """
        )

        # =====================================
        # ZERO Aurora — реакции
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS message_reactions(
                message_id INTEGER NOT NULL
                    REFERENCES messages(id)
                    ON DELETE CASCADE,

                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                emoji TEXT NOT NULL,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp},

                PRIMARY KEY(
                    message_id,
                    user_id
                )
            )
            """
        )

        # =====================================
        # Избранные сообщения
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS message_favorites(
                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                message_id INTEGER NOT NULL
                    REFERENCES messages(id)
                    ON DELETE CASCADE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp},

                PRIMARY KEY(
                    user_id,
                    message_id
                )
            )
            """
        )

        # =====================================
        # Настройки отдельных диалогов
        # =====================================

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_settings(
                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                peer_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                pinned INTEGER NOT NULL DEFAULT 0,

                archived INTEGER NOT NULL DEFAULT 0,

                muted INTEGER NOT NULL DEFAULT 0,

                pinned_at BIGINT NOT NULL DEFAULT 0,

                alias TEXT NOT NULL DEFAULT '',

                PRIMARY KEY(
                    user_id,
                    peer_id
                )
            )
            """
        )

        # =====================================
        # Закреплённое сообщение
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS chat_pins(
                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                peer_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                message_id INTEGER NOT NULL
                    REFERENCES messages(id)
                    ON DELETE CASCADE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp},

                PRIMARY KEY(
                    user_id,
                    peer_id
                )
            )
            """
        )

        # =====================================
        # Черновики
        # =====================================

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_drafts(
                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                peer_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                body TEXT NOT NULL DEFAULT '',

                updated_at BIGINT NOT NULL DEFAULT 0,

                revision BIGINT NOT NULL DEFAULT 0,

                PRIMARY KEY(
                    user_id,
                    peer_id
                )
            )
            """
        )

        # =====================================
        # Индивидуальный индикатор набора текста
        # =====================================

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_typing(
                sender_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                receiver_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                expires_at BIGINT NOT NULL,

                PRIMARY KEY(
                    sender_id,
                    receiver_id
                )
            )
            """
        )

        # =====================================
        # Скрытые сообщения
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS hidden_messages(
                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                message_id INTEGER NOT NULL
                    REFERENCES messages(id)
                    ON DELETE CASCADE,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp},

                PRIMARY KEY(
                    user_id,
                    message_id
                )
            )
            """
        )

        # =====================================
        # События синхронизации
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS chat_events(
                id {primary},

                user_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                peer_id INTEGER NOT NULL
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                message_id INTEGER,

                event_type TEXT NOT NULL,

                created_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        # =====================================
        # Версии миграций
        # =====================================

        connection.execute(
            f"""
            CREATE TABLE IF NOT EXISTS zero_migrations(
                name TEXT PRIMARY KEY,

                applied_at TEXT NOT NULL
                    DEFAULT {timestamp}
            )
            """
        )

        # =====================================
        # Индексы
        # =====================================

        indexes = (
            """
            CREATE INDEX IF NOT EXISTS sessions_user
            ON sessions(user_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS messages_pair
            ON messages(sender_id, receiver_id, id)
            """,

            """
            CREATE INDEX IF NOT EXISTS messages_recv
            ON messages(receiver_id, sender_id, id)
            """,

            """
            CREATE UNIQUE INDEX IF NOT EXISTS messages_client
            ON messages(sender_id, client_id)
            WHERE client_id IS NOT NULL
            """,

            """
            CREATE INDEX IF NOT EXISTS messages_unread
            ON messages(receiver_id, sender_id, id)
            WHERE read_at IS NULL
            """,

            """
            CREATE INDEX IF NOT EXISTS attachments_message
            ON attachments(message_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS attachments_kind
            ON attachments(kind, message_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS user_blocks_blocked
            ON user_blocks(blocked_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS password_resets_user
            ON password_resets(user_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS reaction_users
            ON message_reactions(user_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS favorite_users
            ON message_favorites(user_id, created_at)
            """,

            """
            CREATE INDEX IF NOT EXISTS chat_settings_pinned
            ON chat_settings(user_id, archived, pinned)
            """,

            """
            CREATE INDEX IF NOT EXISTS chat_typing_receiver
            ON chat_typing(receiver_id, sender_id)
            """,

            """
            CREATE INDEX IF NOT EXISTS chat_events_cursor
            ON chat_events(user_id, peer_id, id)
            """,

            """
            CREATE INDEX IF NOT EXISTS chat_events_created
            ON chat_events(created_at)
            """,
        )

        for sql in indexes:
            connection.execute(sql)

        # Перенос старых токенов выполняется
        # только один раз, а не при каждом запуске.

        migration = connection.execute(
            """
            SELECT 1 FROM zero_migrations
            WHERE name=?
            """,
            ("legacy_sessions_v020",),
        ).fetchone()

        if not migration:
            if PG:
                connection.execute(
                    """
                    INSERT INTO sessions(token, user_id)
                    SELECT token, id
                    FROM users
                    WHERE token IS NOT NULL
                    ON CONFLICT DO NOTHING
                    """
                )
            else:
                connection.execute(
                    """
                    INSERT OR IGNORE
                    INTO sessions(token, user_id)
                    SELECT token, id
                    FROM users
                    WHERE token IS NOT NULL
                    """
                )

            connection.execute(
                """
                UPDATE users
                SET token=NULL
                WHERE token IS NOT NULL
                """
            )

            connection.execute(
                """
                INSERT INTO zero_migrations(name)
                VALUES(?)
                """,
                ("legacy_sessions_v020",),
            )

        connection.commit()

        print(
            "ZERO Aurora database initialized:",
            "PostgreSQL" if PG else "SQLite",
            flush=True,
        )

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def register_database(app):
    init_db()

    app.teardown_appcontext(close_db)

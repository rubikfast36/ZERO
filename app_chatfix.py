# ============================================================
# ZERO 1.0 — REBORN
# Python / Flask / SQLite
# ============================================================

import os
import re
import time
import uuid
import sqlite3
import secrets
from pathlib import Path
from functools import wraps
from datetime import timedelta

from flask import (
    Flask,
    request,
    jsonify,
    session,
    g,
    send_file,
    Response
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from werkzeug.utils import secure_filename


# ============================================================
# CONFIGURATION
# ============================================================

BASE = Path(__file__).resolve().parent

DATA = BASE / "zero_reborn_data"
UPLOADS = DATA / "uploads"

DATA.mkdir(exist_ok=True, mode=0o700)
UPLOADS.mkdir(exist_ok=True, mode=0o700)

DATABASE = DATA / "zero_reborn.db"

SECRET_FILE = DATA / "secret.key"

if not SECRET_FILE.exists():
    try:
        with SECRET_FILE.open("x") as f:
            f.write(secrets.token_hex(48))
        os.chmod(SECRET_FILE, 0o600)
    except FileExistsError:
        pass

app = Flask(__name__)

app.config.update(
    SECRET_KEY=os.environ.get("ZERO_SECRET_KEY")
    or SECRET_FILE.read_text().strip(),

    MAX_CONTENT_LENGTH=32 * 1024 * 1024,

    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",

    SESSION_COOKIE_SECURE=(
        os.environ.get("ZERO_HTTPS") == "1"
    ),

    PERMANENT_SESSION_LIFETIME=timedelta(days=14)
)


# ============================================================
# DATABASE
# ============================================================

def db():
    if "db" not in g:
        g.db = sqlite3.connect(
            DATABASE,
            timeout=15
        )

        g.db.row_factory = sqlite3.Row

        g.db.execute("PRAGMA foreign_keys=ON")
        g.db.execute("PRAGMA busy_timeout=15000")

    return g.db


@app.teardown_appcontext
def close_database(error=None):
    connection = g.pop("db", None)

    if connection:
        connection.close()


def init_database():
    connection = sqlite3.connect(DATABASE)

    connection.execute("PRAGMA journal_mode=WAL")

    connection.executescript("""
    PRAGMA foreign_keys=ON;

    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,

        username TEXT NOT NULL
            UNIQUE COLLATE NOCASE,

        password TEXT NOT NULL,

        display_name TEXT NOT NULL,
        bio TEXT DEFAULT '',
        status TEXT DEFAULT '',

        theme TEXT DEFAULT 'nebula',

        created_at INTEGER NOT NULL,
        last_seen INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,

        sender_id INTEGER NOT NULL,
        receiver_id INTEGER NOT NULL,

        body TEXT DEFAULT '',

        reply_id INTEGER,

        attachment TEXT,
        filename TEXT,
        kind TEXT,

        created_at INTEGER NOT NULL,

        edited INTEGER DEFAULT 0,
        is_read INTEGER DEFAULT 0,

        client_id TEXT,

        FOREIGN KEY(sender_id) REFERENCES users(id),
        FOREIGN KEY(receiver_id) REFERENCES users(id),

        FOREIGN KEY(reply_id)
            REFERENCES messages(id)
            ON DELETE SET NULL,

        UNIQUE(sender_id, client_id)
    );

    CREATE TABLE IF NOT EXISTS reactions (
        message_id INTEGER,
        user_id INTEGER,
        emoji TEXT NOT NULL,

        PRIMARY KEY(message_id, user_id),

        FOREIGN KEY(message_id)
            REFERENCES messages(id)
            ON DELETE CASCADE,

        FOREIGN KEY(user_id)
            REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS marks (
        user_id INTEGER,
        message_id INTEGER,
        kind TEXT,

        PRIMARY KEY(user_id, message_id, kind),

        FOREIGN KEY(user_id)
            REFERENCES users(id),

        FOREIGN KEY(message_id)
            REFERENCES messages(id)
            ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS blocks (
        user_id INTEGER,
        target_id INTEGER,

        PRIMARY KEY(user_id, target_id),

        FOREIGN KEY(user_id)
            REFERENCES users(id),

        FOREIGN KEY(target_id)
            REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS typing (
        user_id INTEGER,
        target_id INTEGER,
        updated INTEGER,

        PRIMARY KEY(user_id, target_id),

        FOREIGN KEY(user_id)
            REFERENCES users(id),

        FOREIGN KEY(target_id)
            REFERENCES users(id)
    );

    CREATE INDEX IF NOT EXISTS idx_messages_chat
        ON messages(sender_id, receiver_id, id);

    CREATE INDEX IF NOT EXISTS idx_messages_unread
        ON messages(receiver_id, is_read);

    """)

    connection.commit()
    connection.close()


init_database()


# ============================================================
# HELPERS
# ============================================================

def now():
    return int(time.time())


def error(text, status=400):
    return jsonify(error=text), status


def current_user():
    return session.get("uid")


def payload():
    data = request.get_json(silent=True)

    return data if isinstance(data, dict) else {}


def clean_text(value, limit):
    if not isinstance(value, str):
        return ""

    return value.strip()[:limit]


def integer(value):
    try:
        result = int(value)

        if 0 < result < 2**63:
            return result

    except (TypeError, ValueError, OverflowError):
        pass

    return None


def require_login(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not current_user():
            return error("Необходима авторизация", 401)

        return function(*args, **kwargs)

    return wrapper


def user_exists(uid):
    return db().execute(
        "SELECT 1 FROM users WHERE id=?",
        (uid,)
    ).fetchone() is not None


def blocked(a, b):
    return db().execute("""
        SELECT 1 FROM blocks
        WHERE (user_id=? AND target_id=?)
           OR (user_id=? AND target_id=?)
    """, (a, b, b, a)).fetchone() is not None


def accessible_message(mid):
    uid = current_user()

    return db().execute("""
        SELECT * FROM messages
        WHERE id=?
        AND (sender_id=? OR receiver_id=?)
    """, (mid, uid, uid)).fetchone()


def valid_reply(reply_id, uid, peer):
    if not reply_id:
        return True

    return db().execute("""
        SELECT 1 FROM messages

        WHERE id=?

        AND (
            (sender_id=? AND receiver_id=?)
            OR
            (sender_id=? AND receiver_id=?)
        )
    """, (
        reply_id, uid, peer, peer, uid
    )).fetchone() is not None


@app.before_request
def protect_api():
    if request.path.startswith("/api/"):
        if request.method in ("POST", "PUT", "DELETE", "PATCH"):
            if request.headers.get("X-Zero-Request") != "1":
                return error("Недопустимый запрос", 403)


@app.after_request
def response_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"

    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"

    return response


@app.errorhandler(413)
def too_large(e):
    return error("Файл слишком большой. Максимум 30 МБ", 413)


# ============================================================
# AUTHENTICATION
# ============================================================

@app.post("/api/register")
def register():
    data = payload()

    username = clean_text(
        data.get("username"), 30
    ).lower()

    password = data.get("password", "")

    if not re.fullmatch(r"[a-z0-9_]{3,24}", username):
        return error(
            "Имя: 3–24 символа, английские буквы, цифры и _"
        )

    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        return error("Пароль должен содержать от 8 до 128 символов")

    try:
        cursor = db().execute("""
            INSERT INTO users (
                username,
                password,
                display_name,
                created_at,
                last_seen
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            username,
            generate_password_hash(password),
            username,
            now(),
            now()
        ))

        db().commit()

    except sqlite3.IntegrityError:
        return error("Это имя уже занято", 409)

    session.clear()

    session["uid"] = cursor.lastrowid
    session.permanent = True

    return jsonify(ok=True)


@app.post("/api/login")
def login():
    data = payload()

    username = clean_text(
        data.get("username"), 30
    ).lower()

    password = data.get("password", "")

    if not isinstance(password, str) or len(password) > 128:
        return error("Неверное имя или пароль", 401)

    user = db().execute("""
        SELECT * FROM users
        WHERE username=?
    """, (username,)).fetchone()

    if not user or not check_password_hash(
        user["password"],
        password
    ):
        return error("Неверное имя или пароль", 401)

    session.clear()
    session["uid"] = user["id"]
    session.permanent = True

    db().execute("""
        UPDATE users SET last_seen=?
        WHERE id=?
    """, (now(), user["id"]))

    db().commit()

    return jsonify(ok=True)


@app.post("/api/logout")
def logout():
    uid = current_user()

    if uid:
        db().execute("""
            UPDATE users SET last_seen=0
            WHERE id=?
        """, (uid,))

        db().commit()

    session.clear()

    return jsonify(ok=True)


# ============================================================
# PROFILE
# ============================================================

@app.get("/api/me")
@require_login
def me():
    user = db().execute("""
        SELECT id, username, display_name,
               bio, status, theme, created_at

        FROM users WHERE id=?
    """, (current_user(),)).fetchone()

    if not user:
        session.clear()
        return error("Аккаунт не найден", 401)

    return jsonify(user=dict(user))


@app.put("/api/me")
@require_login
def update_profile():
    data = payload()

    name = clean_text(data.get("display_name"), 40)
    bio = clean_text(data.get("bio"), 300)
    status = clean_text(data.get("status"), 80)

    theme = data.get("theme", "nebula")

    if theme not in (
        "nebula",
        "ocean",
        "sakura",
        "emerald",
        "blackout",
        "sunset"
    ):
        theme = "nebula"

    if not name:
        return error("Введите отображаемое имя")

    db().execute("""
        UPDATE users

        SET display_name=?,
            bio=?,
            status=?,
            theme=?

        WHERE id=?
    """, (
        name,
        bio,
        status,
        theme,
        current_user()
    ))

    db().commit()

    return jsonify(ok=True)


@app.post("/api/presence")
@require_login
def presence():
    db().execute("""
        UPDATE users SET last_seen=?
        WHERE id=?
    """, (now(), current_user()))

    db().commit()

    return jsonify(ok=True)


# ============================================================
# CONTACTS
# ============================================================

@app.get("/api/users")
@require_login
def users():
    uid = current_user()

    rows = db().execute("""
        SELECT
            u.id,
            u.username,
            u.display_name,
            u.bio,
            u.status,
            u.last_seen,

            (
                SELECT COUNT(*)
                FROM messages m
                WHERE m.sender_id=u.id
                AND m.receiver_id=?
                AND m.is_read=0

            ) AS unread,

            (
                SELECT m.created_at
                FROM messages m

                WHERE
                    (m.sender_id=? AND m.receiver_id=u.id)
                    OR
                    (m.receiver_id=? AND m.sender_id=u.id)

                ORDER BY m.id DESC
                LIMIT 1

            ) AS last_time,

            (
                SELECT CASE
                    WHEN m.body!='' THEN m.body
                    WHEN m.kind='image' THEN 'Фотография'
                    WHEN m.kind='audio' THEN 'Голосовое сообщение'
                    WHEN m.kind='circle' THEN 'Видеокружок'
                    WHEN m.kind='video' THEN 'Видео'
                    ELSE 'Файл'
                END

                FROM messages m

                WHERE
                    (m.sender_id=? AND m.receiver_id=u.id)
                    OR
                    (m.receiver_id=? AND m.sender_id=u.id)

                ORDER BY m.id DESC
                LIMIT 1

            ) AS last_body,

            EXISTS(
                SELECT 1 FROM blocks
                WHERE user_id=? AND target_id=u.id
            ) AS blocked_by_me,

            EXISTS(
                SELECT 1 FROM blocks
                WHERE target_id=? AND user_id=u.id
            ) AS blocked_me

        FROM users u

        WHERE u.id!=?

        ORDER BY last_time DESC, u.display_name

    """, (
        uid, uid, uid,
        uid, uid,
        uid, uid, uid
    )).fetchall()

    result = []

    for row in rows:
        user = dict(row)

        user["online"] = (
            not user["blocked_by_me"]
            and not user["blocked_me"]
            and now() - user["last_seen"] < 35
        )

        if user["blocked_by_me"] or user["blocked_me"]:
            user["last_seen"] = 0

        result.append(user)

    return jsonify(users=result)


@app.post("/api/block/<int:target>")
@require_login
def toggle_block(target):
    uid = current_user()

    if uid == target or not user_exists(target):
        return error("Неверный пользователь")

    old = db().execute("""
        SELECT 1 FROM blocks
        WHERE user_id=? AND target_id=?
    """, (uid, target)).fetchone()

    if old:
        db().execute("""
            DELETE FROM blocks
            WHERE user_id=? AND target_id=?
        """, (uid, target))

    else:
        db().execute("""
            INSERT INTO blocks
            VALUES (?, ?)
        """, (uid, target))

    db().commit()

    return jsonify(blocked=not bool(old))


# ============================================================
# MESSAGES
# ============================================================

@app.get("/api/messages/<int:peer>")
@require_login
def get_messages(peer):
    uid = current_user()

    if not user_exists(peer):
        return error("Пользователь не найден", 404)

    before = integer(request.args.get("before"))

    if not before:
        before = 2**63 - 1

    rows = db().execute("""
        SELECT
            m.id,
            m.sender_id,
            m.receiver_id,
            m.body,
            m.reply_id,
            m.filename,
            m.kind,
            m.created_at,
            m.is_read,
            m.edited,
            m.client_id,

            r.body AS reply_body,
            r.kind AS reply_kind,

            EXISTS(
                SELECT 1 FROM marks
                WHERE user_id=?
                AND message_id=m.id
                AND kind='favorite'
            ) AS favorite,

            EXISTS(
                SELECT 1 FROM marks
                WHERE user_id=?
                AND message_id=m.id
                AND kind='pin'
            ) AS pinned

        FROM messages m

        LEFT JOIN messages r
            ON m.reply_id=r.id

        WHERE (
            (m.sender_id=? AND m.receiver_id=?)
            OR
            (m.sender_id=? AND m.receiver_id=?)
        )

        AND m.id < ?

        ORDER BY m.id DESC

        LIMIT 100

    """, (
        uid, uid,
        uid, peer, peer, uid,
        before
    )).fetchall()

    messages = [dict(row) for row in reversed(rows)]

    if messages:
        ids = [m["id"] for m in messages]

        placeholders = ",".join("?" for _ in ids)

        reactions = db().execute(
            f"""
            SELECT message_id, emoji, COUNT(*) AS amount

            FROM reactions

            WHERE message_id IN ({placeholders})

            GROUP BY message_id, emoji
            """,
            ids
        ).fetchall()

        grouped = {}

        for reaction in reactions:
            grouped.setdefault(
                reaction["message_id"], []
            ).append({
                "emoji": reaction["emoji"],
                "count": reaction["amount"]
            })

        for message in messages:
            message["reactions"] = grouped.get(
                message["id"], []
            )

    typing = False

    if not blocked(uid, peer):
        typing = db().execute("""
            SELECT 1 FROM typing

            WHERE user_id=?
            AND target_id=?
            AND updated>?

        """, (
            peer,
            uid,
            now() - 4
        )).fetchone() is not None

    return jsonify(
        messages=messages,
        typing=typing
    )


@app.post("/api/read/<int:peer>")
@require_login
def read_messages(peer):
    data = payload()

    last_id = integer(data.get("last_id"))

    if not last_id:
        return error("Некорректное сообщение")

    db().execute("""
        UPDATE messages
        SET is_read=1

        WHERE sender_id=?
        AND receiver_id=?
        AND id<=?
        AND is_read=0

    """, (
        peer,
        current_user(),
        last_id
    ))

    db().commit()

    return jsonify(ok=True)


@app.post("/api/messages")
@require_login
def send_message():
    data = payload()

    uid = current_user()

    peer = integer(data.get("receiver_id"))
    body = clean_text(data.get("body"), 5000)

    reply_id = integer(data.get("reply_id"))

    client_id = clean_text(
        data.get("client_id"), 80
    ) or uuid.uuid4().hex

    if not peer or not user_exists(peer):
        return error("Пользователь не найден", 404)

    if not body:
        return error("Пустое сообщение")

    if blocked(uid, peer):
        return error("Переписка заблокирована", 403)

    if not valid_reply(reply_id, uid, peer):
        return error("Неверное сообщение для ответа")

    db().execute("""
        INSERT INTO messages (
            sender_id,
            receiver_id,
            body,
            reply_id,
            created_at,
            client_id
        )

        VALUES (?, ?, ?, ?, ?, ?)

        ON CONFLICT(sender_id, client_id)
        DO NOTHING

    """, (
        uid,
        peer,
        body,
        reply_id,
        now(),
        client_id
    ))

    db().execute("""
        DELETE FROM typing
        WHERE user_id=? AND target_id=?
    """, (uid, peer))

    db().commit()

    return jsonify(ok=True)


@app.put("/api/messages/<int:mid>")
@require_login
def edit_message(mid):
    message = accessible_message(mid)

    if not message or message["sender_id"] != current_user():
        return error("Нет доступа", 403)

    if blocked(
        message["sender_id"],
        message["receiver_id"]
    ):
        return error("Переписка заблокирована", 403)

    text = clean_text(payload().get("body"), 5000)

    if not text:
        return error("Введите текст сообщения")

    db().execute("""
        UPDATE messages

        SET body=?, edited=1

        WHERE id=? AND sender_id=?

    """, (text, mid, current_user()))

    db().commit()

    return jsonify(ok=True)


@app.delete("/api/messages/<int:mid>")
@require_login
def delete_message(mid):
    message = accessible_message(mid)

    if not message or message["sender_id"] != current_user():
        return error("Нет доступа", 403)

    db().execute("""
        DELETE FROM messages
        WHERE id=? AND sender_id=?
    """, (mid, current_user()))

    db().commit()

    if message["attachment"]:
        path = UPLOADS / message["attachment"]

        try:
            path.unlink(missing_ok=True)
        except OSError:
            app.logger.warning("Не удалось удалить вложение")

    return jsonify(ok=True)


# ============================================================
# REACTIONS / FAVORITES / PINS
# ============================================================

@app.post("/api/reaction/<int:mid>")
@require_login
def reaction(mid):
    uid = current_user()
    message = accessible_message(mid)

    if not message:
        return error("Сообщение не найдено", 404)

    if blocked(
        message["sender_id"],
        message["receiver_id"]
    ):
        return error("Переписка заблокирована", 403)

    emoji = payload().get("emoji")

    allowed = (
        "❤️", "🔥", "😂", "👍",
        "😢", "😮", "💯", "👎"
    )

    if emoji not in allowed:
        return error("Недоступная реакция")

    old = db().execute("""
        SELECT emoji FROM reactions

        WHERE message_id=? AND user_id=?

    """, (mid, uid)).fetchone()

    if old and old["emoji"] == emoji:
        db().execute("""
            DELETE FROM reactions
            WHERE message_id=? AND user_id=?
        """, (mid, uid))

    else:
        db().execute("""
            INSERT INTO reactions
            VALUES (?, ?, ?)

            ON CONFLICT(message_id, user_id)
            DO UPDATE SET emoji=excluded.emoji

        """, (mid, uid, emoji))

    db().commit()

    return jsonify(ok=True)


@app.post("/api/mark/<int:mid>")
@require_login
def mark_message(mid):
    uid = current_user()
    kind = payload().get("kind")

    if kind not in ("pin", "favorite"):
        return error("Неверный тип отметки")

    if not accessible_message(mid):
        return error("Нет доступа", 403)

    old = db().execute("""
        SELECT 1 FROM marks
        WHERE user_id=? AND message_id=? AND kind=?
    """, (uid, mid, kind)).fetchone()

    if old:
        db().execute("""
            DELETE FROM marks
            WHERE user_id=? AND message_id=? AND kind=?
        """, (uid, mid, kind))

    else:
        db().execute("""
            INSERT INTO marks VALUES (?, ?, ?)
        """, (uid, mid, kind))

    db().commit()

    return jsonify(active=not bool(old))


@app.post("/api/typing/<int:peer>")
@require_login
def typing(peer):
    uid = current_user()

    if not user_exists(peer):
        return error("Пользователь не найден", 404)

    if blocked(uid, peer):
        return error("Переписка заблокирована", 403)

    db().execute("""
        INSERT INTO typing
        VALUES (?, ?, ?)

        ON CONFLICT(user_id, target_id)

        DO UPDATE SET updated=excluded.updated

    """, (uid, peer, now()))

    db().commit()

    return jsonify(ok=True)


# ============================================================
# FILES
# ============================================================

MEDIA_TYPES = {
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".webp": ("image", "image/webp"),
    ".gif": ("image", "image/gif"),

    ".mp4": ("video", "video/mp4"),
    ".webm": ("video", "video/webm"),

    ".mp3": ("audio", "audio/mpeg"),
    ".wav": ("audio", "audio/wav"),
    ".ogg": ("audio", "audio/ogg"),
    ".m4a": ("audio", "audio/mp4"),
    ".weba": ("audio", "audio/webm")
}


@app.post("/api/upload")
@require_login
def upload():
    uid = current_user()

    peer = integer(request.form.get("receiver_id"))

    if not peer or not user_exists(peer):
        return error("Пользователь не найден", 404)

    if blocked(uid, peer):
        return error("Переписка заблокирована", 403)

    file = request.files.get("file")

    if not file or not file.filename:
        return error("Выберите файл")

    original = (
        file.filename.replace("\\", "/")
        .split("/")[-1][:180]
    )

    extension = Path(original).suffix.lower()

    kind = MEDIA_TYPES.get(
        extension, ("file", "")
    )[0]

    if request.form.get("circle") == "1" and kind == "video":
        kind = "circle"

    storage_name = uuid.uuid4().hex

    path = UPLOADS / storage_name

    try:
        file.save(path)

        size = path.stat().st_size

        if not size or size > 30 * 1024 * 1024:
            path.unlink(missing_ok=True)
            return error("Размер файла должен быть до 30 МБ")

        db().execute("""
            INSERT INTO messages (
                sender_id,
                receiver_id,
                body,
                attachment,
                filename,
                kind,
                created_at,
                client_id
            )

            VALUES (?, ?, '', ?, ?, ?, ?, ?)

        """, (
            uid,
            peer,
            storage_name,
            original,
            kind,
            now(),
            uuid.uuid4().hex
        ))

        db().commit()

    except Exception:
        db().rollback()

        path.unlink(missing_ok=True)

        raise

    return jsonify(ok=True)


@app.get("/api/media/<int:mid>")
@require_login
def media(mid):
    message = accessible_message(mid)

    if not message or not message["attachment"]:
        return error("Файл недоступен", 404)

    path = UPLOADS / message["attachment"]

    if not path.is_file():
        return error("Файл не найден", 404)

    original = message["filename"] or "file"

    extension = Path(original).suffix.lower()

    kind, mime = MEDIA_TYPES.get(
        extension,
        ("file", "application/octet-stream")
    )

    download = (
        kind == "file"
        or request.args.get("download") == "1"
    )

    response = send_file(
        path,
        mimetype=mime,
        as_attachment=download,
        download_name=secure_filename(original) or "zero-file",
        conditional=True
    )

    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; sandbox"
    )

    return response


# ============================================================
# USER INTERFACE
# ============================================================

PAGE = r"""
<!DOCTYPE html>

<html lang="ru">

<head>

<meta charset="UTF-8">

<meta name="viewport"
      content="width=device-width, initial-scale=1,
               viewport-fit=cover">

<meta name="theme-color" content="#100e18">

<title>ZERO — Reborn</title>

<style>

:root{
    --bg:#0c0b12;
    --surface:#14121d;
    --panel:#1d1929;
    --input:#100e18;
    --line:#302a40;

    --text:#f3efff;
    --muted:#a69dbb;

    --a:#9667ee;
    --b:#6744ba;

    --other:#252033;

    --green:#58ddb0;
    --red:#ff718f;

    --radius:21px;
}

body[data-theme="ocean"]{
    --bg:#07121e;
    --surface:#0c1d2d;
    --panel:#122a3e;
    --input:#091929;
    --line:#203f59;
    --a:#188fce;
    --b:#2754ae;
    --other:#17354d;
    --muted:#9db9cb;
}

body[data-theme="sakura"]{
    --bg:#1b101a;
    --surface:#241521;
    --panel:#321d2e;
    --input:#170f17;
    --line:#4c2b43;
    --a:#c54c8d;
    --b:#88479b;
    --other:#41263a;
    --muted:#d3a4c1;
}

body[data-theme="emerald"]{
    --bg:#071711;
    --surface:#0e211a;
    --panel:#163128;
    --input:#081a13;
    --line:#265042;
    --a:#13876c;
    --b:#10604d;
    --other:#1c392f;
    --muted:#9fc8b7;
}

body[data-theme="blackout"]{
    --bg:#000;
    --surface:#070707;
    --panel:#121212;
    --input:#050505;
    --line:#252525;
    --a:#585862;
    --b:#303038;
    --other:#1e1e20;
    --muted:#a1a1aa;
}

body[data-theme="sunset"]{
    --bg:#180f12;
    --surface:#22151b;
    --panel:#342026;
    --input:#190f13;
    --line:#513039;
    --a:#d65b50;
    --b:#a13b69;
    --other:#40242d;
    --muted:#d2a4ac;
}

*{
    box-sizing:border-box;
    -webkit-tap-highlight-color:transparent;
}

html,body{
    margin:0;
    width:100%;
    height:100%;
    overflow:hidden;
}

body{
    background:var(--bg);
    color:var(--text);

    font-family:
        Inter,
        -apple-system,
        BlinkMacSystemFont,
        "Segoe UI",
        sans-serif;
}

button,input,textarea,select{
    font:inherit;
}

button{
    border:0;
    color:inherit;
    background:none;
    cursor:pointer;

    transition:
        transform .18s,
        background .2s,
        opacity .2s;
}

button:active{
    transform:scale(.95);
}

button:disabled{
    opacity:.45;
    cursor:default;
}

input,textarea,select{
    color:var(--text);
    background:var(--input);

    border:1px solid var(--line);
    outline:none;

    padding:14px;

    border-radius:16px;

    width:100%;
    min-width:0;
}

input:focus,textarea:focus,select:focus{
    border-color:var(--a);
}

textarea{
    resize:none;
}

::placeholder{
    color:var(--muted);
}

::-webkit-scrollbar{
    width:5px;
}

::-webkit-scrollbar-thumb{
    background:var(--line);
    border-radius:8px;
}

.hidden{
    display:none!important;
}

.muted{
    color:var(--muted);
    font-size:13px;
}

.primary{
    background:linear-gradient(135deg,var(--a),var(--b));
    padding:14px 20px;
    border-radius:16px;
    color:white;
    font-weight:650;
}

.primary:hover{
    filter:brightness(1.12);
}

.danger{
    color:var(--red)!important;
}

.icon{
    min-width:39px;
    height:39px;
    display:grid;
    place-items:center;
    border-radius:14px;
    font-size:20px;
    color:var(--muted);
}

.icon:hover{
    background:var(--panel);
    color:var(--text);
}

.logo{
    font-weight:900;
    font-size:27px;
    letter-spacing:4px;
    background:linear-gradient(120deg,var(--a),#e3ceff);

    background-clip:text;
    -webkit-background-clip:text;
    color:transparent;
}

.avatar{
    width:48px;
    height:48px;
    border-radius:18px;

    flex-shrink:0;

    display:grid;
    place-items:center;

    background:linear-gradient(135deg,var(--a),var(--b));

    position:relative;

    color:white;
    font-weight:750;
    font-size:19px;
}

.avatar.online:after{
    content:"";
    width:11px;
    height:11px;
    position:absolute;

    right:-2px;
    bottom:-2px;

    border:3px solid var(--surface);
    background:var(--green);
    border-radius:50%;
}

.avatar.big{
    width:88px;
    height:88px;
    font-size:33px;
    border-radius:30px;
    margin:0 auto;
}

/* AUTH */

#auth{
    height:100dvh;
    display:grid;
    place-items:center;

    padding:18px;

    background:
        radial-gradient(
            ellipse at 15% 15%,
            #7e42dc25,
            transparent 65%
        ),
        radial-gradient(
            ellipse at 85% 85%,
            #4e35b629,
            transparent 65%
        ),
        var(--bg);
}

.auth-card{
    width:min(400px,100%);
    padding:34px;

    border:1px solid var(--line);
    border-radius:32px;

    background:color-mix(
        in srgb,
        var(--surface) 90%,
        transparent
    );

    backdrop-filter:blur(24px);

    box-shadow:0 30px 120px #0005;

    animation:appear .5s ease;
}

.auth-card h1{
    font-size:27px;
    margin:28px 0 8px;
    letter-spacing:-1px;
}

.auth-card form{
    display:grid;
    gap:13px;
    margin-top:22px;
}

.auth-card .logo{
    font-size:38px;
}

.switch{
    color:var(--a);
    width:100%;
    margin-top:20px;
}

#error{
    color:var(--red);
    font-size:13px;
    margin-top:12px;
}

/* SHELL */

#shell{
    display:grid;
    grid-template-columns:325px minmax(0,1fr);
    height:100dvh;

    animation:appear .35s ease;
}

.sidebar{
    display:flex;
    flex-direction:column;

    background:var(--surface);
    border-right:1px solid var(--line);

    min-height:0;
    min-width:0;
}

.top{
    display:flex;
    align-items:center;
    justify-content:space-between;

    padding:20px;
}

.side-search{
    padding:0 15px 14px;
}

.side-tabs{
    display:flex;
    padding:0 15px 13px;
    gap:6px;
}

.side-tabs button{
    flex:1;
    padding:10px;
    border-radius:13px;
    font-size:13px;
    color:var(--muted);
}

.side-tabs button.active{
    background:var(--panel);
    color:var(--text);
}

#people{
    flex:1;
    overflow-y:auto;
    padding:0 10px;
}

.person{
    display:flex;
    align-items:center;

    width:100%;
    gap:12px;

    padding:12px;
    margin-bottom:4px;

    text-align:left;

    border-radius:19px;
}

.person:hover{
    background:var(--panel);
}

.person.active{
    background:color-mix(
        in srgb,
        var(--a) 20%,
        var(--surface)
    );
}

.person-info{
    min-width:0;
    flex:1;
}

.person-info b,
.person-info span{
    display:block;
    overflow:hidden;
    text-overflow:ellipsis;
    white-space:nowrap;
}

.person-info b{
    margin-bottom:5px;
    font-size:15px;
}

.person-info span{
    font-size:13px;
    color:var(--muted);
}

.person-info span.draft{
    color:var(--a);
}

.badge{
    min-width:22px;
    height:22px;

    display:grid;
    place-items:center;

    border-radius:12px;
    padding:0 6px;

    background:var(--a);
    color:white;

    font-size:11px;
    font-weight:700;
}

.me{
    display:flex;
    align-items:center;
    gap:11px;

    padding:14px;
    border-top:1px solid var(--line);
    text-align:left;
}

/* CHAT */

.main{
    display:flex;
    min-height:0;
    min-width:0;
    position:relative;

    background:
        radial-gradient(
            ellipse at top right,
            color-mix(
                in srgb,
                var(--a) 9%,
                transparent
            ),
            transparent 70%
        ),
        var(--bg);
}

#empty{
    margin:auto;
    text-align:center;
    padding:28px;
}

#empty .logo{
    font-size:54px;
}

#empty h2{
    letter-spacing:-.7px;
}

#chat{
    display:flex;
    flex-direction:column;

    width:100%;

    min-height:0;
    min-width:0;
}

.chat-head{
    display:flex;
    align-items:center;

    padding:13px 18px;
    gap:10px;

    background:var(--surface);
    border-bottom:1px solid var(--line);
}

#peer{
    display:flex;
    align-items:center;
    gap:12px;

    min-width:0;
    flex:1;

    text-align:left;
}

#peer .avatar{
    width:43px;
    height:43px;
    border-radius:16px;
}

#back{
    display:none;
}

#messages{
    display:flex;
    flex-direction:column;

    flex:1;
    overflow-y:auto;

    padding:20px clamp(14px,5vw,75px);

    gap:7px;

    overscroll-behavior:contain;
}

.day{
    margin:15px auto;

    font-size:12px;
    color:var(--muted);

    background:var(--surface);

    padding:7px 15px;
    border-radius:15px;
}

.msg{
    align-self:flex-start;

    max-width:min(80%,640px);

    border-radius:
        var(--radius)
        var(--radius)
        var(--radius)
        6px;

    background:var(--other);

    padding:11px 15px 8px;

    position:relative;

    overflow-wrap:anywhere;

    line-height:1.42;
    font-size:15px;

    animation:messageIn .22s ease;
}

.msg.mine{
    align-self:flex-end;

    border-radius:
        var(--radius)
        var(--radius)
        6px
        var(--radius);

    background:linear-gradient(
        135deg,
        var(--a),
        var(--b)
    );

    color:white;
}

.msg:hover .msg-menu{
    opacity:1;
}

.msg-menu{
    display:inline-flex;

    color:inherit;

    opacity:.65;

    padding:0 3px;
}

.body-text{
    white-space:pre-wrap;
    word-break:break-word;
    user-select:text;
}

.meta{
    display:flex;
    align-items:center;
    justify-content:flex-end;

    gap:6px;

    margin-top:5px;

    font-size:11px;
    opacity:.8;
}

.receipt{
    font-weight:750;
}

.receipt.read{
    color:#b1f4ff;
}

.quote{
    display:block;

    text-align:left;
    width:100%;

    margin-bottom:7px;

    background:#ffffff10;
    border-left:3px solid #d9b7ff;

    padding:8px 10px;
    border-radius:8px;

    font-size:13px;

    overflow:hidden;
    text-overflow:ellipsis;
    white-space:nowrap;
}

.reactions{
    display:flex;
    gap:5px;

    margin-top:7px;

    flex-wrap:wrap;
}

.reaction{
    background:#0002;
    border:1px solid #ffffff20;

    padding:4px 8px;

    font-size:13px;
    border-radius:14px;
}

.msg img{
    max-width:100%;
    max-height:380px;

    border-radius:15px;
    display:block;

    cursor:zoom-in;
}

.msg video{
    max-width:100%;
    max-height:400px;

    border-radius:15px;

    display:block;
}

.msg audio{
    width:260px;
    max-width:100%;
    height:42px;
}

.msg video.circle{
    width:220px;
    height:220px;

    object-fit:cover;
    border-radius:50%;
}

.file{
    display:block;
    color:inherit;
    padding:10px;
    text-decoration:none;
}

#reply{
    margin:0 16px 8px;

    padding:12px 15px;

    background:var(--panel);
    border-radius:15px;

    border-left:3px solid var(--a);

    display:flex;
    align-items:center;
    justify-content:space-between;

    gap:12px;
}

#replyText{
    white-space:nowrap;
    overflow:hidden;
    text-overflow:ellipsis;

    flex:1;
    font-size:13px;
}

.composer{
    display:flex;
    align-items:flex-end;

    gap:5px;

    padding:12px 16px;
    padding-bottom:max(12px,env(safe-area-inset-bottom));

    background:var(--surface);

    border-top:1px solid var(--line);
}

#message{
    min-height:46px;
    max-height:145px;

    border-radius:20px;

    line-height:20px;

    padding:12px 15px;
}

#send{
    min-width:46px;
    height:46px;
    padding:0;

    border-radius:17px;
    font-size:21px;
}

#down{
    position:absolute;

    right:22px;
    bottom:90px;

    width:44px;
    height:44px;

    background:var(--panel);
    border:1px solid var(--line);

    border-radius:50%;

    box-shadow:0 8px 30px #0004;

    font-size:22px;
}

#recording{
    background:var(--panel);

    margin:8px 16px;
    padding:13px;
    border-radius:17px;

    display:flex;
    align-items:center;

    gap:12px;
}

#recordTime{
    flex:1;
}

.record-dot{
    width:10px;
    height:10px;

    border-radius:50%;
    background:var(--red);

    animation:pulse 1s infinite;
}

#camera{
    width:220px;
    height:220px;

    object-fit:cover;
    border-radius:50%;

    margin:12px auto;
}

/* MODALS */

#overlay{
    position:fixed;
    inset:0;

    display:flex;
    align-items:center;
    justify-content:center;

    padding:16px;

    background:#06050bc2;
    backdrop-filter:blur(13px);

    z-index:100;
}

#panel{
    background:var(--surface);

    border:1px solid var(--line);

    width:min(460px,100%);

    max-height:85dvh;
    overflow-y:auto;

    padding:22px;

    border-radius:28px;

    box-shadow:0 30px 100px #0007;

    animation:appear .25s ease;
}

.panel-head{
    display:flex;
    align-items:center;
    justify-content:space-between;

    margin-bottom:18px;
}

.panel-head h2{
    margin:0;
    font-size:20px;
}

.stack{
    display:grid;
    gap:12px;
}

.action{
    display:block;
    width:100%;

    padding:14px 15px;

    border-radius:14px;

    text-align:left;
    color:var(--text);
}

.action:hover{
    background:var(--panel);
}

.emoji-row{
    display:flex;
    justify-content:space-between;
    flex-wrap:wrap;
    gap:4px;

    background:var(--panel);

    padding:8px;
    border-radius:18px;

    margin-bottom:8px;
}

.emoji-row button{
    padding:7px;
    font-size:22px;
}

.emoji-row button:hover{
    transform:scale(1.25);
}

.theme-grid{
    display:grid;
    grid-template-columns:repeat(2,1fr);
    gap:10px;
}

.theme-option{
    height:74px;

    border-radius:17px;
    color:white;

    font-weight:650;
}

.search-item{
    width:100%;
    padding:15px;

    background:var(--panel);
    border-radius:16px;

    text-align:left;

    overflow-wrap:anywhere;

    display:grid;
    gap:6px;
}

#toast{
    position:fixed;

    bottom:30px;
    left:50%;

    transform:translate(-50%,20px);
    opacity:0;

    pointer-events:none;

    padding:13px 20px;

    width:max-content;
    max-width:90%;

    border-radius:18px;

    background:var(--panel);

    border:1px solid var(--line);

    box-shadow:0 10px 45px #0005;

    z-index:200;

    transition:.25s ease;

    font-size:14px;
}

#toast.show{
    opacity:1;
    transform:translate(-50%,0);
}

.highlight{
    animation:highlight 1.7s ease!important;
}

.privacy #messages,
.privacy .person-info span{
    filter:blur(7px);
    transition:filter .2s;
}

.privacy #messages:hover,
.privacy .person-info span:hover{
    filter:none;
}

@keyframes appear{
    from{
        opacity:0;
        transform:translateY(18px) scale(.98);
    }
    to{
        opacity:1;
        transform:none;
    }
}

@keyframes messageIn{
    from{
        opacity:0;
        transform:translateY(7px) scale(.98);
    }
    to{
        opacity:1;
        transform:none;
    }
}

@keyframes pulse{
    50%{
        opacity:.3;
        transform:scale(.75);
    }
}

@keyframes highlight{
    0%,40%{
        box-shadow:0 0 0 3px #c7a4ff,
                   0 0 35px #9b64ff60;
    }
    100%{
        box-shadow:none;
    }
}

@media(max-width:760px){

    #shell{
        display:block;
    }

    .sidebar,.main{
        height:100dvh;
    }

    .main{
        display:none;
    }

    #shell.open .sidebar{
        display:none;
    }

    #shell.open .main{
        display:flex;
    }

    #back{
        display:grid;
    }

    .chat-head{
        padding:10px 8px;
        gap:4px;
    }

    .composer{
        padding-left:7px;
        padding-right:7px;
        gap:2px;
    }

    .composer .icon{
        min-width:33px;
        height:43px;
        font-size:18px;
    }

    #messages{
        padding:15px 10px;
    }

    .msg{
        max-width:88%;
    }

    #overlay{
        align-items:flex-end;
        padding:0;
    }

    #panel{
        width:100%;
        border-radius:28px 28px 0 0;

        padding-bottom:max(
            22px,
            env(safe-area-inset-bottom)
        );
    }
}

@media(prefers-reduced-motion:reduce){
    *,*::before,*::after{
        animation:none!important;
        transition:none!important;
        scroll-behavior:auto!important;
    }
}

</style>

</head>

<body>

<!-- AUTH -->

<section id="auth">

    <div class="auth-card">

        <div class="logo">ZERO</div>

        <h1 id="authTitle">С возвращением</h1>

        <div class="muted" id="authSub">
            Войди, чтобы продолжить общение
        </div>

        <form id="authForm">

            <input id="username"
                   placeholder="Имя пользователя"
                   autocomplete="username"
                   maxlength="24"
                   required>

            <input id="password"
                   type="password"
                   placeholder="Пароль"
                   autocomplete="current-password"
                   maxlength="128"
                   required>

            <button class="primary" id="authButton">
                Войти
            </button>

        </form>

        <div id="error"></div>

        <button class="switch" id="authSwitch">
            Создать аккаунт
        </button>

    </div>

</section>

<!-- APPLICATION -->

<div id="shell" class="hidden">

    <aside class="sidebar">

        <div class="top">

            <div class="logo">ZERO</div>

            <div>

                <button class="icon"
                        id="settings"
                        title="Настройки">
                    ⚙
                </button>

            </div>

        </div>

        <div class="side-search">

            <input id="q"
                   placeholder="Поиск пользователей…">

        </div>

        <div class="side-tabs">

            <button id="tabChats" class="active">
                Чаты
            </button>

            <button id="tabPeople">
                Люди
            </button>

        </div>

        <div id="people"></div>

        <button class="me" id="meButton"></button>

    </aside>

    <main class="main">

        <div id="empty">

            <div class="logo">ZERO</div>

            <h2>Общение без лишнего</h2>

            <p class="muted">
                Выбери переписку или найди собеседника
            </p>

        </div>

        <section id="chat" class="hidden">

            <header class="chat-head">

                <button class="icon" id="back">
                    ‹
                </button>

                <button id="peer"></button>

                <button class="icon"
                        id="searchChat"
                        title="Поиск">
                    ⌕
                </button>

                <button class="icon"
                        id="chatMenu"
                        title="Меню">
                    ⋯
                </button>

            </header>

            <div id="messages"></div>

            <button id="down" class="hidden">
                ↓
            </button>

            <div id="reply" class="hidden">

                <div id="replyText"></div>

                <button class="icon" id="cancelReply">
                    ×
                </button>

            </div>

            <video id="camera"
                   class="hidden"
                   autoplay
                   muted
                   playsinline>
            </video>

            <div id="recording" class="hidden">

                <div class="record-dot"></div>

                <span id="recordTime">00:00</span>

                <button id="cancelRecord" class="danger">
                    Отмена
                </button>

                <button id="stopRecord" class="primary">
                    Готово
                </button>

            </div>

            <form class="composer" id="sendForm">

                <button type="button"
                        class="icon"
                        id="attach"
                        title="Вложение">
                    ＋
                </button>

                <button type="button"
                        class="icon"
                        id="emoji"
                        title="Эмодзи">
                    ☺
                </button>

                <textarea id="message"
                          rows="1"
                          maxlength="5000"
                          placeholder="Сообщение…"></textarea>

                <button type="button"
                        class="icon"
                        id="voice"
                        title="Голосовое сообщение">
                    🎙
                </button>

                <button type="button"
                        class="icon"
                        id="circle"
                        title="Видеокружок">
                    ◉
                </button>

                <button class="primary"
                        id="send"
                        title="Отправить">
                    ➤
                </button>

            </form>

            <input id="file"
                   type="file"
                   class="hidden">

        </section>

    </main>

</div>

<div id="overlay" class="hidden">

    <section id="panel"
             role="dialog"
             aria-modal="true">
    </section>

</div>

<div id="toast" role="status"></div>


<script>

'use strict';

const $ = id => document.getElementById(id);

let me = null;

let users = [];

let selected = null;

let messages = [];

let replying = null;

let register = false;

let tab = 'chats';

let timer = null;

let toastTimer = null;

let loadSequence = 0;

let accountSequence = 0;

let typingAt = 0;

let lastSignature = '';

let sending = false;

let recorder = null;

let recordingTimer = null;

let recordingSequence = 0;

let mediaStream = null;

let mediaPreviewURL = null;

let recordingType = '';

let userLoading = false;

let loadingMessages = false;

let pendingRefresh = false;

let peerTyping = false;


function h(tag, cls='', text=''){
    const element = document.createElement(tag);

    if(cls) element.className = cls;

    if(text !== null && text !== undefined){
        element.textContent = text;
    }

    return element;
}


function button(text, fn, cls='action'){
    const element = h('button', cls, text);

    element.type = 'button';

    element.onclick = async event => {
        try{
            await fn(event);
        }catch(e){
            toast(e.message);
        }
    };

    return element;
}


function toast(text){
    const element = $('toast');

    element.textContent = String(text);

    element.classList.add('show');

    clearTimeout(toastTimer);

    toastTimer = setTimeout(()=>{
        element.classList.remove('show');
    },2800);
}


async function api(url, method='GET', data=null){

    const options = {
        method,

        headers:{
            'X-Zero-Request':'1'
        },

        credentials:'same-origin'
    };

    if(data instanceof FormData){
        options.body = data;

    }else if(data !== null){

        options.headers['Content-Type'] =
            'application/json';

        options.body = JSON.stringify(data);
    }

    let response;

    try{
        response = await fetch(url,options);
    }catch{
        throw Error('Нет соединения с сервером');
    }

    const result = await response.json().catch(()=>({
        error:'Ошибка сервера'
    }));

    if(!response.ok){

        if(response.status===401 && me){
            leave();
        }

        throw Error(
            result.error || 'Ошибка запроса'
        );
    }

    return result;
}


function avatar(user){
    const name =
        user.display_name ||
        user.username ||
        '?';

    const element = h(
        'div',
        'avatar'+(user.online?' online':''),
        [...name][0].toUpperCase()
    );

    return element;
}


function formatTime(timestamp){
    return new Date(timestamp*1000)
        .toLocaleTimeString('ru-RU',{
            hour:'2-digit',
            minute:'2-digit'
        });
}


function dateLabel(timestamp){

    const date = new Date(timestamp*1000);

    const today = new Date();

    const yesterday = new Date();

    yesterday.setDate(today.getDate()-1);

    if(date.toDateString()===today.toDateString()){
        return 'Сегодня';
    }

    if(date.toDateString()===yesterday.toDateString()){
        return 'Вчера';
    }

    return date.toLocaleDateString('ru-RU',{
        day:'numeric',
        month:'long',
        year:'numeric'
    });
}


function scrollBottom(){

    const box = $('messages');

    box.scrollTop = box.scrollHeight;
}


function messageLabel(m){

    return m.body || ({
        image:'Фотография',
        audio:'Голосовое сообщение',
        video:'Видео',
        circle:'Видеокружок',
        file:'Файл'
    })[m.kind] || 'Сообщение';
}


// ==========================================================
// AUTH
// ==========================================================

$('authSwitch').onclick = ()=>{

    register = !register;

    $('authTitle').textContent = register
        ? 'Создай аккаунт'
        : 'С возвращением';

    $('authSub').textContent = register
        ? 'Начни общение в ZERO'
        : 'Войди, чтобы продолжить общение';

    $('authButton').textContent = register
        ? 'Зарегистрироваться'
        : 'Войти';

    $('authSwitch').textContent = register
        ? 'Уже есть аккаунт'
        : 'Создать аккаунт';

    $('password').autocomplete = register
        ? 'new-password'
        : 'current-password';

    $('error').textContent = '';
};


$('authForm').onsubmit = async event=>{

    event.preventDefault();

    $('authButton').disabled = true;

    $('error').textContent = '';

    try{

        await api(
            register ? '/api/register' : '/api/login',
            'POST',
            {
                username:$('username').value,
                password:$('password').value
            }
        );

        $('password').value = '';

        await enter();

    }catch(e){

        $('error').textContent = e.message;

    }finally{

        $('authButton').disabled = false;
    }
};


async function enter(){

    const sequence = ++accountSequence;

    const data = await api('/api/me');

    if(sequence!==accountSequence) return;

    me = data.user;

    document.body.dataset.theme = me.theme;

    $('auth').classList.add('hidden');

    $('shell').classList.remove('hidden');

    paintMe();

    await loadUsers();

    if(sequence!==accountSequence) return;

    if(!users.some(u=>u.last_time)){
        setTab('people');
    }

    clearInterval(timer);

    let tick = 0;

    timer = setInterval(()=>{

        if(document.hidden || !me) return;

        tick++;

        if(selected){
            loadMessages().catch(()=>{});
        }

        if(tick%3===0){
            loadUsers().catch(()=>{});
        }

        if(tick%5===0){
            api('/api/presence','POST').catch(()=>{});
        }

    },2000);

    api('/api/presence','POST').catch(()=>{});
}


function leave(){

    accountSequence++;

    clearInterval(timer);

    closeChat();

    closeModal();

    me = null;

    users = [];

    $('people').replaceChildren();

    $('meButton').replaceChildren();

    $('shell').classList.add('hidden');

    $('auth').classList.remove('hidden');

    document.body.dataset.theme = 'nebula';

    document.body.classList.remove('privacy');
}


function paintMe(){

    if(!me) return;

    const info = h('div','person-info');

    info.append(
        h('b','',me.display_name),
        h('span','','@'+me.username)
    );

    $('meButton').replaceChildren(
        avatar(me),
        info,
        h('span','','⚙')
    );
}


// ==========================================================
// USERS
// ==========================================================

async function loadUsers(){

    if(userLoading || !me) return;

    userLoading = true;

    const sequence = accountSequence;

    try{

        const data = await api('/api/users');

        if(sequence!==accountSequence || !me) return;

        users = data.users;

        if(selected){

            const updated = users.find(
                u=>u.id===selected.id
            );

            if(updated){
                selected = updated;
                paintHeader();
            }
        }

        renderUsers();

    }finally{
        userLoading = false;
    }
}


function draftKey(user){

    return 'zero_draft_'+me.id+'_'+user.id;
}


function readDraft(user){

    if(!me || !user) return '';

    try{
        return localStorage.getItem(
            draftKey(user)
        ) || '';

    }catch{
        return '';
    }
}


function saveDraft(){

    if(!me || !selected) return;

    try{

        const text = $('message').value;

        if(text.trim()){
            localStorage.setItem(
                draftKey(selected),
                text
            );
        }else{
            localStorage.removeItem(
                draftKey(selected)
            );
        }

    }catch{}
}


function setTab(value){

    tab = value;

    $('tabChats').classList.toggle(
        'active',
        value==='chats'
    );

    $('tabPeople').classList.toggle(
        'active',
        value==='people'
    );

    renderUsers();
}


$('tabChats').onclick = ()=>setTab('chats');

$('tabPeople').onclick = ()=>setTab('people');

$('q').oninput = renderUsers;


function renderUsers(){

    if(!me) return;

    const query = $('q').value.trim().toLowerCase();

    const box = $('people');

    const fragment = document.createDocumentFragment();

    let list = users.filter(user=>{

        const name = (
            user.display_name+' '+user.username
        ).toLowerCase();

        return name.includes(query) && (
            tab==='people' ||
            user.last_time ||
            readDraft(user)
        );
    });

    if(tab==='chats' && !query){

        list = [{
            ...me,
            display_name:'Избранное',
            username:'saved',
            saved:true,
            online:false
        }, ...list];
    }

    if(!list.length){

        const empty = h(
            'div',
            'muted',
            'Здесь пока пусто'
        );

        empty.style.padding = '25px';

        fragment.append(empty);
    }

    list.forEach(user=>{

        const element = button(
            '',
            ()=>openChat(user),
            'person'+(
                selected?.id===user.id
                    ? ' active'
                    : ''
            )
        );

        const info = h('div','person-info');

        const draft = readDraft(user);

        let subtitle = user.saved
            ? 'Личные заметки и файлы'
            : tab==='chats'
                ? user.last_body || ''
                : user.online
                    ? 'В сети'
                    : '@'+user.username;

        if(draft && selected?.id!==user.id){
            subtitle='Черновик: '+draft;
        }

        const sub = h('span','',subtitle);

        if(draft && selected?.id!==user.id){
            sub.classList.add('draft');
        }

        info.append(
            h('b','',user.display_name),
            sub
        );

        const av = avatar(user);

        if(user.saved){
            av.textContent = '★';
        }

        element.append(av,info);

        if(user.unread){

            element.append(
                h(
                    'span',
                    'badge',
                    user.unread>99?'99+':user.unread
                )
            );
        }

        fragment.append(element);
    });

    box.replaceChildren(fragment);
}


// ==========================================================
// CHAT
// ==========================================================

function paintHeader(){

    if(!selected) return;

    const info = h('div','person-info');

    let status = selected.online
        ? 'В сети'
        : 'Не в сети';

    if(selected.saved){
        status='Только вы';

    }else if(
        selected.blocked_by_me ||
        selected.blocked_me
    ){
        status='Переписка заблокирована';

    }else if(peerTyping){
        status='печатает…';
    }

    const sub = h('span','',status);

    if(selected.online || peerTyping){
        sub.style.color='var(--green)';
    }

    info.append(
        h('b','',selected.display_name),
        sub
    );

    const av = avatar(selected);

    if(selected.saved) av.textContent='★';

    $('peer').replaceChildren(av,info);

    const disabled = Boolean(
        selected.blocked_by_me ||
        selected.blocked_me
    );

    for(const id of [
        'message','send','attach','voice','circle'
    ]){
        $(id).disabled = disabled;
    }
}


function clearReply(){

    replying=null;

    $('reply').classList.add('hidden');

    $('replyText').textContent='';
}


function openChat(user){

    saveDraft();

    cancelRecording();

    closeModal();

    clearReply();

    loadSequence++;

    selected=user;

    messages=[];

    peerTyping=false;

    lastSignature='';

    $('messages').replaceChildren();

    $('empty').classList.add('hidden');

    $('chat').classList.remove('hidden');

    $('shell').classList.add('open');

    $('message').value=readDraft(user);

    resizeInput();

    paintHeader();

    renderUsers();

    loadMessages(true).catch(e=>toast(e.message));

    if(matchMedia('(hover:hover)').matches){
        $('message').focus();
    }
}


function closeChat(){

    saveDraft();

    cancelRecording();

    clearReply();

    loadSequence++;

    selected=null;

    messages=[];

    lastSignature='';

    $('message').value='';

    $('messages').replaceChildren();

    $('chat').classList.add('hidden');

    $('empty').classList.remove('hidden');

    $('shell').classList.remove('open');

    renderUsers();
}


$('back').onclick=closeChat;

$('cancelReply').onclick=clearReply;


// ==========================================================
// MESSAGE RENDERING
// ==========================================================

function renderMedia(m,element){

    if(!m.kind) return;

    const url='/api/media/'+m.id;

    if(m.kind==='image'){

        const image=h('img');

        image.src=url;

        image.loading='lazy';

        image.alt=m.filename||'Фотография';

        image.onclick=()=>{

            const content=modal('Фотография');

            const big=h('img');

            big.src=url;

            big.style.width='100%';

            big.style.borderRadius='18px';

            const download=h(
                'a','file','↓ Скачать фотографию'
            );

            download.href=url+'?download=1';

            content.append(big,download);
        };

        element.append(image);

    }else if(
        m.kind==='video' ||
        m.kind==='circle'
    ){

        const video=h(
            'video',
            m.kind==='circle'?'circle':''
        );

        video.src=url;

        video.controls=true;

        video.playsInline=true;

        video.preload='metadata';

        element.append(video);

    }else if(m.kind==='audio'){

        const audio=h('audio');

        audio.src=url;

        audio.controls=true;

        audio.preload='metadata';

        const speed=button('1×',()=>{

            const next=audio.playbackRate===1
                ? 1.5
                : audio.playbackRate===1.5
                    ? 2
                    : 1;

            audio.playbackRate=next;

            speed.textContent=next+'×';

        },'reaction');

        element.append(audio,speed);

    }else{

        const link=h(
            'a','file',
            '📄 '+(m.filename||'Файл')
        );

        link.href=url+'?download=1';

        element.append(link);
    }
}


$('messages').addEventListener('play',event=>{

    $('messages').querySelectorAll(
        'audio,video'
    ).forEach(media=>{

        if(media!==event.target){
            media.pause();
        }
    });

},true);


function renderMessage(m){

    const own=m.sender_id===me.id;

    const element=h(
        'div',
        'msg'+(own?' mine':'')
    );

    element.dataset.id=m.id;

    if(m.reply_id){

        const quote=button(
            '↪ '+(
                m.reply_body ||
                'Вложение'
            ),
            ()=>jumpTo(m.reply_id),
            'quote'
        );

        element.append(quote);
    }

    if(m.body){

        element.append(
            h('div','body-text',m.body)
        );
    }

    renderMedia(m,element);

    const meta=h('div','meta');

    if(m.pinned) meta.append('📌');

    if(m.favorite) meta.append('★');

    if(m.edited) meta.append('изм.');

    meta.append(
        h('span','',formatTime(m.created_at))
    );

    if(own && !selected.saved){

        meta.append(
            h(
                'span',
                'receipt'+(m.is_read?' read':''),
                m.is_read?'✓✓':'✓'
            )
        );
    }

    meta.append(
        button(
            '•••',
            ()=>messageMenu(m),
            'msg-menu'
        )
    );

    element.append(meta);

    if(m.reactions?.length){

        const reactions=h('div','reactions');

        for(const reaction of m.reactions){

            reactions.append(
                button(
                    reaction.emoji+' '+reaction.count,
                    ()=>react(m.id,reaction.emoji),
                    'reaction'
                )
            );
        }

        element.append(reactions);
    }

    element.oncontextmenu=event=>{

        if(event.target.closest('video,audio,a')){
            return;
        }

        event.preventDefault();

        messageMenu(m);
    };

    element.ondblclick=event=>{

        if(event.target.closest(
            'button,video,audio,img,a'
        )) return;

        react(m.id,'❤️').catch(e=>toast(e.message));
    };

    let hold=null;

    let startX=0;

    let startY=0;

    element.addEventListener('touchstart',event=>{

        if(event.target.closest(
            'button,video,audio,img,a'
        )) return;

        const point=event.touches[0];

        startX=point.clientX;

        startY=point.clientY;

        hold=setTimeout(()=>{
            messageMenu(m);
        },550);

    },{passive:true});

    element.addEventListener('touchmove',event=>{

        const point=event.touches[0];

        if(
            Math.abs(point.clientX-startX)>10 ||
            Math.abs(point.clientY-startY)>10
        ){
            clearTimeout(hold);
        }

    },{passive:true});

    for(const event of ['touchend','touchcancel']){

        element.addEventListener(event,()=>{
            clearTimeout(hold);
        },{passive:true});
    }

    return element;
}


function renderMessages(forceBottom=false){

    const box=$('messages');

    const bottom=(
        box.scrollHeight-
        box.scrollTop-
        box.clientHeight
    )<130;

    const oldTop=box.scrollTop;

    const oldElements=new Map(
        [...box.querySelectorAll('.msg')].map(
            el=>[Number(el.dataset.id),el]
        )
    );

    const wanted=new Set(messages.map(m=>m.id));

    for(const [id,element] of oldElements){

        if(!wanted.has(id)) element.remove();
    }

    box.querySelectorAll(
        '.day,.empty-note'
    ).forEach(el=>el.remove());

    let previous='';

    let cursor=box.firstElementChild;

    for(const m of messages){

        const signature=JSON.stringify(m);

        let element=oldElements.get(m.id);

        if(!element || element._signature!==signature){

            const updated=renderMessage(m);

            updated._signature=signature;

            if(element){

                const media=element.querySelector(
                    'audio,video'
                );

                const replacement=updated.querySelector(
                    'audio,video'
                );

                if(media && replacement && !media.paused){

                    const speed=media.playbackRate;

                    const position=media.currentTime;

                    replacement.playbackRate=speed;

                    replacement.currentTime=position;

                    replacement.play().catch(()=>{});
                }

                if(cursor===element) cursor=updated;

                element.replaceWith(updated);
            }

            element=updated;
        }

        if(element!==cursor){
            box.insertBefore(element,cursor);
        }

        const day=dateLabel(m.created_at);

        if(day!==previous){

            element.before(h('div','day',day));

            previous=day;
        }

        cursor=element.nextElementSibling;
    }

    if(!messages.length){

        const empty=h(
            'div',
            'muted empty-note',
            'Здесь пока тихо. Напиши первое сообщение.'
        );

        empty.style.margin='auto';

        box.append(empty);
    }

    if(forceBottom || bottom){
        scrollBottom();
    }else{
        box.scrollTop=oldTop;
    }
}


async function loadMessages(force=false){

    if(!selected || !me) return;

    if(loadingMessages){

        pendingRefresh=true;

        return;
    }

    loadingMessages=true;

    const peer=selected.id;

    const sequence=loadSequence;

    try{

        const result=await api(
            '/api/messages/'+peer
        );

        if(
            sequence!==loadSequence ||
            selected?.id!==peer ||
            !me
        ) return;

        peerTyping=result.typing;

        paintHeader();

        const signature=JSON.stringify(
            result.messages
        );

        if(signature!==lastSignature || force){

            messages=result.messages;

            lastSignature=signature;

            renderMessages(force);
        }

        const unread=messages.filter(
            m=>m.sender_id!==me.id && !m.is_read
        );

        if(unread.length && !document.hidden){

            await api(
                '/api/read/'+peer,
                'POST',
                {
                    last_id:unread[unread.length-1].id
                }
            );

            loadUsers().catch(()=>{});
        }

    }finally{

        loadingMessages=false;

        if(pendingRefresh){

            pendingRefresh=false;

            if(selected){

                loadMessages().catch(()=>{});
            }
        }
    }
}


function jumpTo(id){

    const element=$('messages').querySelector(
        '.msg[data-id="'+Number(id)+'"]'
    );

    if(!element){

        toast('Сообщение вне загруженной истории');

        return;
    }

    element.scrollIntoView({
        behavior:'smooth',
        block:'center'
    });

    element.classList.remove('highlight');

    void element.offsetWidth;

    element.classList.add('highlight');
}


$('messages').onscroll=()=>{

    const box=$('messages');

    $('down').classList.toggle(
        'hidden',
        box.scrollHeight-
        box.scrollTop-
        box.clientHeight<300
    );
};


$('down').onclick=()=>{

    $('messages').scrollTo({
        top:$('messages').scrollHeight,
        behavior:'smooth'
    });
};


// ==========================================================
// COMPOSER
// ==========================================================

function resizeInput(){

    const input=$('message');

    input.style.height='auto';

    input.style.height=Math.min(
        145,
        input.scrollHeight
    )+'px';
}


$('message').oninput=()=>{

    resizeInput();

    saveDraft();

    if(
        selected &&
        !selected.saved &&
        $('message').value.trim() &&
        Date.now()-typingAt>1600
    ){

        typingAt=Date.now();

        api(
            '/api/typing/'+selected.id,
            'POST'
        ).catch(()=>{});
    }
};


$('message').onkeydown=event=>{

    if(
        event.key==='Enter' &&
        !event.shiftKey &&
        !event.isComposing &&
        matchMedia('(hover:hover)').matches
    ){

        event.preventDefault();

        $('sendForm').requestSubmit();
    }
};


$('sendForm').onsubmit=async event=>{

    event.preventDefault();

    if(sending || !selected) return;

    const input=$('message');

    const original=input.value;

    const text=original.trim();

    if(!text) return;

    const peer=selected.id;

    const sequence=loadSequence;

    const replyId=replying?.id||null;

    sending=true;

    const clientId=crypto.randomUUID?.() ||
        Date.now()+'-'+Math.random();

    try{

        await api('/api/messages','POST',{

            receiver_id:peer,

            body:text,

            reply_id:replyId,

            client_id:clientId
        });

        if(
            selected?.id===peer &&
            loadSequence===sequence
        ){

            if(input.value===original){

                input.value='';

                resizeInput();

                saveDraft();
            }

            if(replying?.id===replyId || !replyId){
                clearReply();
            }

            loadMessages(true).catch(()=>{});

            input.focus();
        }

        loadUsers().catch(()=>{});

    }catch(e){

        toast(e.message);

    }finally{

        sending=false;
    }
};


$('emoji').onclick=()=>{

    const input=$('message');

    const start=input.selectionStart;

    const end=input.selectionEnd;

    const content=modal('Эмодзи');

    const grid=h('div','emoji-row');

    const emojis=(
        '😀 😃 😁 😂 🤣 😊 😍 🥰 😎 🤔 '+
        '😭 😡 🥺 😴 🫡 🤩 🙃 😏 😇 🤯 '+
        '❤️ 🧡 💛 💚 💙 💜 🖤 🤍 💔 💕 '+
        '🔥 ✨ ⭐ 🎉 🚀 👍 👎 👏 🤝 🫶 💯'
    ).split(' ');

    emojis.forEach(emoji=>{

        grid.append(button(emoji,()=>{

            if(input.value.length-end+start+
               emoji.length>5000) return;

            input.setRangeText(
                emoji,
                start,
                end,
                'end'
            );

            closeModal();

            input.focus();

            input.dispatchEvent(new Event('input'));

        },''));
    });

    content.append(grid);
};


// ==========================================================
// MODALS
// ==========================================================

function modal(title){

    closeModal();

    $('overlay').classList.remove('hidden');

    const panel=$('panel');

    const header=h('div','panel-head');

    header.append(
        h('h2','',title),
        button('×',closeModal,'icon')
    );

    const content=h('div','stack');

    panel.replaceChildren(header,content);

    return content;
}


function closeModal(){

    $('overlay').classList.add('hidden');

    $('panel').replaceChildren();

    if(mediaPreviewURL){

        URL.revokeObjectURL(mediaPreviewURL);

        mediaPreviewURL=null;
    }
}


$('overlay').onclick=event=>{

    if(event.target===$('overlay')){
        closeModal();
    }
};


document.addEventListener('keydown',event=>{

    if(event.key==='Escape'){

        if(!$('overlay').classList.contains('hidden')){
            closeModal();

        }else if(replying){
            clearReply();
        }
    }

    if(
        (event.ctrlKey || event.metaKey) &&
        event.code==='KeyF' &&
        selected
    ){

        event.preventDefault();

        openSearch();
    }
});


// ==========================================================
// MESSAGE ACTIONS
// ==========================================================

async function react(id,emoji){

    await api(
        '/api/reaction/'+id,
        'POST',
        {emoji}
    );

    await loadMessages();
}


async function markMessage(id,kind){

    const result=await api(
        '/api/mark/'+id,
        'POST',
        {kind}
    );

    toast(
        result.active
            ? kind==='pin'
                ? 'Сообщение закреплено'
                : 'Добавлено в избранное'
            : 'Отметка удалена'
    );

    await loadMessages();
}


function messageMenu(m){

    const content=modal('Действия');

    const row=h('div','emoji-row');

    for(const emoji of [
        '❤️','🔥','😂','👍',
        '😢','😮','💯','👎'
    ]){

        row.append(
            button(emoji,async()=>{

                closeModal();

                await react(m.id,emoji);

            },'')
        );
    }

    content.append(row);

    content.append(button('↩ Ответить',()=>{

        replying=m;

        $('replyText').textContent=
            'Ответ: '+messageLabel(m);

        $('reply').classList.remove('hidden');

        closeModal();

        $('message').focus();
    }));

    if(m.body){

        content.append(button('⧉ Копировать',async()=>{

            if(!navigator.clipboard){
                throw Error('Буфер обмена недоступен');
            }

            await navigator.clipboard.writeText(m.body);

            closeModal();

            toast('Скопировано');
        }));

        content.append(button('➤ Переслать',()=>{

            const targets=modal('Переслать сообщение');

            for(const user of users){

                if(user.blocked_me || user.blocked_by_me){
                    continue;
                }

                targets.append(button(
                    user.display_name,
                    async()=>{

                        await api('/api/messages','POST',{
                            receiver_id:user.id,
                            body:m.body
                        });

                        closeModal();

                        toast('Сообщение переслано');

                        loadUsers().catch(()=>{});
                    }
                ));
            }
        }));
    }

    content.append(button(

        m.pinned
            ? '📌 Открепить'
            : '📌 Закрепить',

        async()=>{

            closeModal();

            await markMessage(m.id,'pin');
        }
    ));

    content.append(button(

        m.favorite
            ? '★ Убрать из избранного'
            : '☆ Добавить в избранное',

        async()=>{

            closeModal();

            await markMessage(m.id,'favorite');
        }
    ));

    if(m.kind){

        const download=h(
            'a',
            'file',
            '↓ Скачать вложение'
        );

        download.href=
            '/api/media/'+m.id+'?download=1';

        content.append(download);
    }

    if(m.sender_id===me.id){

        if(m.body){

            content.append(button(
                '✎ Редактировать',
                ()=>{

                    const editor=modal(
                        'Изменить сообщение'
                    );

                    const field=h('textarea');

                    field.rows=5;

                    field.maxLength=5000;

                    field.value=m.body;

                    editor.append(field);

                    editor.append(button(
                        'Сохранить',
                        async()=>{

                            await api(
                                '/api/messages/'+m.id,
                                'PUT',
                                {body:field.value}
                            );

                            closeModal();

                            await loadMessages();

                            loadUsers().catch(()=>{});

                        },
                        'primary'
                    ));
                }
            ));
        }

        content.append(button(

            'Удалить у всех',

            ()=>{

                const confirmBox=modal(
                    'Удалить сообщение?'
                );

                confirmBox.append(
                    h(
                        'div',
                        'muted',
                        'Это действие нельзя отменить.'
                    )
                );

                confirmBox.append(button(

                    'Подтвердить удаление',

                    async()=>{

                        await api(
                            '/api/messages/'+m.id,
                            'DELETE'
                        );

                        closeModal();

                        await loadMessages();

                        loadUsers().catch(()=>{});

                        toast('Сообщение удалено');

                    },

                    'action danger'
                ));
            },

            'action danger'
        ));
    }
}


// ==========================================================
// SEARCH
// ==========================================================

function openSearch(mode='all'){

    if(!selected) return;

    const content=modal('Поиск в переписке');

    const query=h('input');

    query.placeholder='Что найти?';

    const tabs=h('div','side-tabs');

    tabs.style.padding='0';

    const result=h('div','stack');

    const count=h('div','muted');

    const types=[
        ['all','Все'],
        ['pin','📌'],
        ['favorite','★'],
        ['media','Медиа'],
        ['audio','🎙']
    ];

    let active=mode;

    function render(){

        result.replaceChildren();

        const q=query.value.trim().toLowerCase();

        const list=[...messages].reverse().filter(m=>{

            if(active==='pin' && !m.pinned) return false;

            if(active==='favorite' && !m.favorite){
                return false;
            }

            if(active==='media' &&
               !['image','video','circle'].includes(m.kind)){
                return false;
            }

            if(active==='audio' && m.kind!=='audio'){
                return false;
            }

            return (
                messageLabel(m)+' '+(m.filename||'')
            ).toLowerCase().includes(q);
        });

        count.textContent=
            'Найдено: '+list.length+
            ' · Среди последних 100 сообщений';

        for(const m of list){

            const item=button('',()=>{

                closeModal();

                jumpTo(m.id);

            },'search-item');

            item.append(
                h(
                    'small',
                    'muted',
                    dateLabel(m.created_at)+
                    ' · '+formatTime(m.created_at)
                ),

                h(
                    'span',
                    '',
                    messageLabel(m).slice(0,200)
                )
            );

            result.append(item);
        }

        for(const element of tabs.children){

            element.classList.toggle(
                'active',
                element.dataset.mode===active
            );
        }
    }

    types.forEach(([key,label])=>{

        const b=button(label,()=>{

            active=key;

            render();

        },'');

        b.dataset.mode=key;

        tabs.append(b);
    });

    query.oninput=render;

    content.append(query,tabs,count,result);

    render();

    query.focus();
}


$('searchChat').onclick=()=>openSearch();


$('chatMenu').onclick=()=>{

    const content=modal('Меню переписки');

    content.append(

        button('🔍 Поиск сообщений',()=>{
            openSearch();
        }),

        button('📌 Закреплённые',()=>{
            openSearch('pin');
        }),

        button('⭐ Избранные сообщения',()=>{
            openSearch('favorite');
        }),

        button('🖼 Медиафайлы',()=>{
            openSearch('media');
        }),

        button('🎙 Голосовые сообщения',()=>{
            openSearch('audio');
        }),

        button('🎨 Оформление',openThemes)
    );
};


// ==========================================================
// FILES
// ==========================================================

$('attach').onclick=()=>{

    if(selected) $('file').click();
};


async function upload(file,peer,circle=false){

    if(!file || !peer) return;

    if(file.size>30*1024*1024){

        toast('Файл больше 30 МБ');

        return;
    }

    const form=new FormData();

    form.append('file',file);

    form.append('receiver_id',peer);

    form.append('circle',circle?'1':'0');

    toast('Загрузка файла…');

    await api('/api/upload','POST',form);

    toast('Файл отправлен');

    if(selected?.id===peer){

        loadMessages(true).catch(()=>{});
    }

    loadUsers().catch(()=>{});
}


$('file').onchange=async event=>{

    const file=event.target.files[0];

    event.target.value='';

    if(!file || !selected) return;

    const peer=selected.id;

    try{

        await upload(file,peer);

    }catch(e){

        toast(e.message);
    }
};


// ==========================================================
// VOICE AND VIDEO RECORDING
// ==========================================================

function stopTracks(){

    if(mediaStream){

        mediaStream.getTracks().forEach(
            track=>track.stop()
        );

        mediaStream=null;
    }

    $('camera').srcObject=null;

    $('camera').classList.add('hidden');

    $('recording').classList.add('hidden');

    clearInterval(recordingTimer);
}


function cancelRecording(){

    recordingSequence++;

    if(recorder){

        recorder.onstop=null;

        recorder.ondataavailable=null;

        if(recorder.state!=='inactive'){

            try{
                recorder.stop();
            }catch{}
        }
    }

    recorder=null;

    stopTracks();
}


async function startRecording(video=false){

    if(!selected) return;

    if(recorder){

        toast('Сначала заверши текущую запись');

        return;
    }

    if(
        !window.isSecureContext ||
        !navigator.mediaDevices?.getUserMedia ||
        !window.MediaRecorder
    ){

        toast('Для записи необходим HTTPS или localhost');

        return;
    }

    const sequence=++recordingSequence;

    const peer=selected.id;

    $('voice').disabled=true;

    $('circle').disabled=true;

    try{

        const stream=await navigator.mediaDevices.getUserMedia({

            audio:{
                echoCancellation:true,
                noiseSuppression:true,
                autoGainControl:true
            },

            video:video ? {

                facingMode:'user',

                width:{ideal:480},

                height:{ideal:480}

            } : false
        });

        if(
            sequence!==recordingSequence ||
            selected?.id!==peer
        ){

            stream.getTracks().forEach(t=>t.stop());

            return;
        }

        mediaStream=stream;

        recordingType=video?'video':'audio';

        if(video){

            $('camera').srcObject=stream;

            $('camera').classList.remove('hidden');

            $('camera').play().catch(()=>{});
        }

        const choices=video

            ? [
                'video/webm;codecs=vp8,opus',
                'video/webm',
                'video/mp4'
            ]

            : [
                'audio/webm;codecs=opus',
                'audio/ogg;codecs=opus',
                'audio/mp4'
            ];

        const type=choices.find(
            t=>MediaRecorder.isTypeSupported(t)
        );

        const localRecorder=new MediaRecorder(

            stream,

            type ? {mimeType:type} : undefined
        );

        recorder=localRecorder;

        const chunks=[];

        let total=0;

        const started=Date.now();

        localRecorder.ondataavailable=event=>{

            if(event.data?.size){

                chunks.push(event.data);

                total+=event.data.size;

                if(
                    total>28*1024*1024 &&
                    localRecorder.state==='recording'
                ){
                    localRecorder.stop();
                }
            }
        };

        localRecorder.onerror=()=>{

            cancelRecording();

            toast('Ошибка записи');
        };

        localRecorder.onstop=()=>{

            if(sequence!==recordingSequence) return;

            stopTracks();

            recorder=null;

            const mime=localRecorder.mimeType ||
                (video?'video/webm':'audio/webm');

            const blob=new Blob(chunks,{type:mime});

            if(blob.size<1000){

                toast('Запись слишком короткая');

                return;
            }

            const ext=video

                ? mime.includes('mp4')
                    ? '.mp4'
                    : '.webm'

                : mime.includes('ogg')
                    ? '.ogg'
                    : mime.includes('mp4')
                        ? '.m4a'
                        : '.weba';

            const file=new File(

                [blob],

                (video?'circle-':'voice-')+
                Date.now()+ext,

                {type:mime}
            );

            const content=modal(
                video?'Предпросмотр кружка':'Предпросмотр голосового'
            );

            mediaPreviewURL=URL.createObjectURL(blob);

            const preview=h(video?'video':'audio');

            preview.controls=true;

            preview.src=mediaPreviewURL;

            preview.style.width='100%';

            if(video){

                preview.style.aspectRatio='1';

                preview.style.objectFit='cover';

                preview.style.borderRadius='50%';

                preview.playsInline=true;
            }

            const send=button(

                'Отправить',

                async()=>{

                    if(selected?.id!==peer){

                        toast('Переписка изменилась');

                        return;
                    }

                    send.disabled=true;

                    try{

                        await upload(file,peer,video);

                        closeModal();

                    }finally{

                        send.disabled=false;
                    }
                },

                'primary'
            );

            content.append(

                preview,

                send,

                button(
                    'Удалить запись',
                    closeModal,
                    'action danger'
                )
            );
        };

        $('recording').classList.remove('hidden');

        $('recordTime').textContent='00:00';

        localRecorder.start(250);

        recordingTimer=setInterval(()=>{

            const seconds=Math.floor(
                (Date.now()-started)/1000
            );

            $('recordTime').textContent=

                String(Math.floor(seconds/60))
                    .padStart(2,'0')

                +':'+

                String(seconds%60)
                    .padStart(2,'0');

            if(
                seconds>=(video?30:300) &&
                localRecorder.state==='recording'
            ){

                localRecorder.stop();
            }

        },200);

    }catch(e){

        if(sequence===recordingSequence){

            cancelRecording();

            toast(

                e.name==='NotAllowedError'

                    ? 'Разреши доступ к микрофону и камере'

                    : 'Не удалось начать запись'
            );
        }

    }finally{

        if(selected) paintHeader();
    }
}


$('voice').onclick=()=>startRecording(false);

$('circle').onclick=()=>startRecording(true);

$('cancelRecord').onclick=cancelRecording;

$('stopRecord').onclick=()=>{

    if(recorder?.state==='recording'){
        recorder.stop();
    }
};


window.addEventListener('pagehide',()=>{

    saveDraft();

    cancelRecording();
});


// ==========================================================
// PROFILES
// ==========================================================

function editProfile(){

    const content=modal('Мой профиль');

    const av=avatar(me);

    av.classList.add('big');

    const name=h('input');

    name.value=me.display_name;

    name.placeholder='Отображаемое имя';

    name.maxLength=40;

    const status=h('input');

    status.value=me.status||'';

    status.placeholder='Статус';

    status.maxLength=80;

    const bio=h('textarea');

    bio.value=me.bio||'';

    bio.rows=4;

    bio.placeholder='О себе';

    bio.maxLength=300;

    content.append(

        av,

        h('div','muted','@'+me.username),

        name,

        status,

        bio,

        button(

            'Сохранить профиль',

            async()=>{

                await api('/api/me','PUT',{

                    display_name:name.value,

                    bio:bio.value,

                    status:status.value,

                    theme:me.theme
                });

                const data=await api('/api/me');

                me=data.user;

                paintMe();

                closeModal();

                toast('Профиль сохранён');

            },

            'primary'
        )
    );
}


$('meButton').onclick=editProfile;


$('peer').onclick=()=>{

    if(!selected || selected.saved) return;

    const user=selected;

    const content=modal('Профиль');

    const av=avatar(user);

    av.classList.add('big');

    content.append(

        av,

        h('h2','',user.display_name),

        h('div','muted','@'+user.username),

        h(
            'div',
            '',
            user.status || 'Статус не указан'
        ),

        h(
            'div',
            'muted',
            user.bio || 'Пользователь ничего не рассказал о себе'
        ),

        button(

            user.blocked_by_me
                ? 'Разблокировать'
                : 'Заблокировать',

            async()=>{

                const data=await api(
                    '/api/block/'+user.id,
                    'POST'
                );

                closeModal();

                await loadUsers();

                toast(
                    data.blocked
                        ? 'Пользователь заблокирован'
                        : 'Пользователь разблокирован'
                );

            },

            'action danger'
        )
    );
};


// ==========================================================
// THEMES
// ==========================================================

const themes=[

    ['nebula','Nebula','#9767ed','#55359a'],

    ['ocean','Ocean','#168acb','#204893'],

    ['sakura','Sakura','#d35b94','#884398'],

    ['emerald','Emerald','#15957a','#0b5845'],

    ['blackout','Blackout','#303039','#050505'],

    ['sunset','Sunset','#e87252','#922e67']
];


function openThemes(){

    const content=modal('ZERO Themes');

    content.append(

        h(
            'div',
            'muted',
            'Выбери оформление приложения'
        )
    );

    const grid=h('div','theme-grid');

    themes.forEach(([key,name,a,b])=>{

        const option=button(

            (me.theme===key?'✓ ':'')+name,

            async()=>{

                await api('/api/me','PUT',{

                    display_name:me.display_name,

                    bio:me.bio,

                    status:me.status,

                    theme:key
                });

                me.theme=key;

                document.body.dataset.theme=key;

                closeModal();

                toast('Установлена тема '+name);

            },

            'theme-option'
        );

        option.style.background=
            'linear-gradient(135deg,'+a+','+b+')';

        grid.append(option);
    });

    content.append(grid);
}


// ==========================================================
// SETTINGS
// ==========================================================

$('settings').onclick=()=>{

    const content=modal('Настройки ZERO');

    content.append(

        button(
            '👤 Мой профиль',
            editProfile
        ),

        button(
            '🎨 Оформление',
            openThemes
        ),

        button(
            '⭐ Личные заметки',
            ()=>{

                openChat({

                    ...me,

                    saved:true,

                    display_name:'Избранное',

                    online:false
                });
            }
        ),

        button(

            '👁 Режим конфиденциальности',

            ()=>{

                document.body.classList.toggle(
                    'privacy'
                );

                closeModal();

                toast(

                    document.body.classList.contains(
                        'privacy'
                    )

                    ? 'Размытие включено'

                    : 'Размытие отключено'
                );
            }
        ),

        button(

            '🚫 Заблокированные пользователи',

            ()=>{

                const list=modal(
                    'Заблокированные'
                );

                const blocked=users.filter(
                    user=>user.blocked_by_me
                );

                if(!blocked.length){

                    list.append(
                        h(
                            'div',
                            'muted',
                            'Нет заблокированных пользователей'
                        )
                    );
                }

                blocked.forEach(user=>{

                    list.append(button(

                        user.display_name+
                        ' — разблокировать',

                        async()=>{

                            await api(
                                '/api/block/'+user.id,
                                'POST'
                            );

                            await loadUsers();

                            closeModal();

                            toast('Пользователь разблокирован');
                        }
                    ));
                });
            }
        ),

        button(

            'Выйти из аккаунта',

            ()=>{

                const confirmBox=modal(
                    'Выйти из ZERO?'
                );

                confirmBox.append(

                    h(
                        'div',
                        'muted',
                        'Для продолжения потребуется повторный вход.'
                    ),

                    button(

                        'Выйти',

                        async()=>{

                            await api(
                                '/api/logout',
                                'POST'
                            );

                            leave();
                        },

                        'action danger'
                    ),

                    button(
                        'Отмена',
                        closeModal
                    )
                );
            },

            'action danger'
        ),

        h(
            'div',
            'muted',
            'ZERO 1.0 · Reborn Edition'
        )
    );
};


// ==========================================================
// START
// ==========================================================

document.addEventListener('visibilitychange',()=>{

    if(!document.hidden && me){

        api('/api/presence','POST').catch(()=>{});

        loadUsers().catch(()=>{});

        if(selected){
            loadMessages().catch(()=>{});
        }
    }
});


enter().catch(()=>{

    if(!me){

        $('auth').classList.remove('hidden');

        $('shell').classList.add('hidden');
    }
});

</script>

</body>

</html>
"""


# ============================================================
# ROUTES
# ============================================================

@app.get("/")
def index():
    return Response(
        PAGE,
        content_type="text/html; charset=utf-8"
    )


@app.get("/health")
def health():
    return jsonify(
        status="ok",
        application="ZERO",
        version="1.0"
    )


# ============================================================
# START
# ============================================================

if __name__ == "__main__":

    print()
    print("==========================================")
    print("           ZERO 1.0 — REBORN")
    print("==========================================")
    print(" Local: http://127.0.0.1:5000")
    print("==========================================")
    print()

    app.run(
        host=os.environ.get("ZERO_HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=False
    )

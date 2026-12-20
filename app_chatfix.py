"""
ZERO v0.20 — Aurora
Main Flask application.
"""

import os
import re
import json
import time
import math
import secrets
import threading

from collections import deque
from datetime import datetime, timezone
from functools import wraps

from flask import (
    Flask,
    g,
    request,
    jsonify,
    render_template,
)

from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

from zero_database import (
    PG,
    DB_ERRORS,
    db,
    one,
    many,
    transaction,
    insert_id,
    utc_now,
    register_database,
)

from zero_features import (
    blocked,
    event,
    conversation_event,
    add_message_features,
    register_features,
)

from zero_mail import register_mail
from zero_media import register_media, delete_media_files


VERSION = "0.20"
CODENAME = "Aurora"

MAX_MESSAGE_LENGTH = 2000
MAX_MEDIA_BYTES = 25 * 1024 * 1024

app = Flask(__name__)

app.config.update(
    MAX_CONTENT_LENGTH=MAX_MEDIA_BYTES + 1024 * 1024,
    JSON_SORT_KEYS=False,
    TEMPLATES_AUTO_RELOAD=False,
)

app.json.ensure_ascii = False

register_database(app)


# =============================================
# Общие функции
# =============================================

def error(text, status=400):
    return jsonify(error=text), status


def payload():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def uid():
    return int(g.user["id"])


def clean_text(value):
    if not isinstance(value, str):
        return ""

    return " ".join(value.split())


def safe_int(value, default=0):
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return default


def clamp(value, minimum, maximum, default):
    try:
        number = float(value)

        if not math.isfinite(number):
            return default

        return max(minimum, min(maximum, number))

    except (ValueError, TypeError, OverflowError):
        return default


def valid_color(value, default):
    if (
        isinstance(value, str)
        and re.fullmatch(r"#[0-9a-fA-F]{6}", value)
    ):
        return value.lower()

    return default


def client_ip():
    return request.remote_addr or "unknown"


# =============================================
# Ограничение частоты запросов
# =============================================

_rate_store = {}
_rate_lock = threading.Lock()


def rate_ok(key, limit, window):
    now = time.monotonic()

    with _rate_lock:
        bucket = _rate_store.get(key)

        if bucket is None:
            bucket = deque()
            _rate_store[key] = bucket

        while bucket and now - bucket[0] >= window:
            bucket.popleft()

        if len(bucket) >= limit:
            return False

        bucket.append(now)

        if len(_rate_store) > 10000:
            expired = [
                k
                for k, values in _rate_store.items()
                if not values or now - values[-1] > 3600
            ]

            for old in expired:
                _rate_store.pop(old, None)

        return True


def too_many():
    return error(
        "Слишком много запросов. Подожди немного.",
        429,
    )


# =============================================
# Защитные HTTP-заголовки
# =============================================

@app.after_request
def security_headers(response):

    response.headers.setdefault(
        "X-Content-Type-Options",
        "nosniff",
    )

    response.headers.setdefault(
        "X-Frame-Options",
        "DENY",
    )

    response.headers.setdefault(
        "Referrer-Policy",
        "strict-origin-when-cross-origin",
    )

    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(self), microphone=(self), geolocation=()",
    )

    response.headers.setdefault(
        "Cross-Origin-Resource-Policy",
        "same-origin",
    )

    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "media-src 'self' blob: data:; "
        "connect-src 'self'; "
        "font-src 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'",
    )

    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = (
            "private, no-store"
        )

    return response


# =============================================
# Обработка ошибок
# =============================================

@app.errorhandler(Exception)
def handle_exception(exc):

    connection = g.get("db")

    if connection is not None:
        try:
            connection.rollback()
        except Exception:
            pass

    if isinstance(exc, HTTPException):

        messages = {
            400: "Некорректный запрос",
            401: "Войди в аккаунт заново",
            403: "Доступ запрещён",
            404: "Ничего не найдено",
            405: "Метод не поддерживается",
            413: "Файл слишком большой",
            429: "Слишком много запросов",
        }

        if request.path.startswith("/api/"):
            return error(
                messages.get(
                    exc.code,
                    "Ошибка запроса",
                ),
                exc.code or 500,
            )

        return exc

    app.logger.exception(
        "Unhandled ZERO server error"
    )

    return error(
        "Ошибка сервера. Попробуй ещё раз.",
        500,
    )


# =============================================
# Авторизация
# =============================================

def auth_required(fn):

    @wraps(fn)
    def wrapped(*args, **kwargs):

        header = request.headers.get(
            "Authorization",
            "",
        )

        if not header.startswith("Bearer "):
            return error(
                "Необходима авторизация",
                401,
            )

        token = header[7:].strip()

        if not token or len(token) > 256:
            return error(
                "Войди в аккаунт заново",
                401,
            )

        user = one(
            """
            SELECT
                u.id,
                u.username,
                u.display_name,
                u.show_custom_statuses,
                u.privacy_online,
                u.privacy_typing,
                u.privacy_receipts,
                u.notification_preview

            FROM sessions s

            JOIN users u
                ON u.id=s.user_id

            WHERE s.token=?
            """,
            (token,),
        )

        if not user:
            return error(
                "Сеанс завершён. Войди заново.",
                401,
            )

        g.user = user
        g.token = token

        return fn(*args, **kwargs)

    return wrapped


def create_session(user_id):

    token = secrets.token_urlsafe(32)

    device = request.headers.get(
        "User-Agent",
        "",
    )[:250]

    db().execute(
        """
        INSERT INTO sessions(
            token,
            user_id,
            last_active,
            device_name
        )

        VALUES(?,?,?,?)
        """,
        (
            token,
            user_id,
            utc_now(),
            device,
        ),
    )

    # Текущий вход + девять предыдущих.

    db().execute(
        """
        DELETE FROM sessions

        WHERE user_id=?
        AND token<>?

        AND token NOT IN(
            SELECT token
            FROM sessions

            WHERE user_id=?
            AND token<>?

            ORDER BY created_at DESC, token DESC

            LIMIT 9
        )
        """,
        (
            user_id,
            token,
            user_id,
            token,
        ),
    )

    return token


# =============================================
# Главная страница
# =============================================

@app.get("/")
def home():

    return (
        render_template(
            "index.html",
            version=VERSION,
            codename=CODENAME,
        ),
        200,
        {
            "Cache-Control": "no-cache",
        },
    )


@app.get("/api/health")
def health():

    try:
        db().execute(
            "SELECT 1"
        ).fetchone()

        return jsonify(
            status="ok",
            database="ok",
            version=VERSION,
        )

    except Exception:

        app.logger.exception(
            "Database health check failed"
        )

        return jsonify(
            status="error",
            database="error",
        ), 503


# =============================================
# Вход и выход
# =============================================

@app.post("/api/register")
def old_register():

    return error(
        "Подтверди электронную почту для регистрации"
    )


@app.post("/api/login")
def login():

    if not rate_ok(
        f"login:{client_ip()}",
        10,
        60,
    ):
        return too_many()

    data = payload()

    username = data.get("username")
    password = data.get("password")

    if not isinstance(username, str):
        return error("Введи имя пользователя")

    if not isinstance(password, str):
        return error("Введи пароль")

    username = username.strip()

    if not username or len(username) > 254:
        return error("Некорректное имя или почта")

    if not password or len(password) > 200:
        return error("Некорректный пароль")

    if "@" in username:

        user = one(
            """
            SELECT id,username,password_hash
            FROM users
            WHERE email=?
            """,
            (username.lower(),),
        )

    else:

        where = (
            "LOWER(username)=LOWER(?)"
            if PG
            else "username=?"
        )

        user = one(
            f"""
            SELECT id,username,password_hash
            FROM users
            WHERE {where}
            """,
            (username,),
        )

    if not user or not check_password_hash(
        user["password_hash"],
        password,
    ):
        return error(
            "Неверное имя или пароль",
            401,
        )

    with transaction():

        token = create_session(user["id"])

        db().execute(
            """
            UPDATE users
            SET last_seen=?
            WHERE id=?
            """,
            (
                utc_now(),
                user["id"],
            ),
        )

    return jsonify(
        token=token,
        user={
            "id": user["id"],
            "username": user["username"],
        },
    )


@app.post("/api/logout")
@auth_required
def logout():

    with transaction() as connection:

        connection.execute(
            """
            DELETE FROM sessions
            WHERE token=?
            """,
            (g.token,),
        )

    return jsonify(ok=True)


@app.post("/api/logout/all")
@auth_required
def logout_all():

    with transaction() as connection:

        connection.execute(
            """
            DELETE FROM sessions
            WHERE user_id=?
            """,
            (uid(),),
        )

        connection.execute(
            """
            UPDATE users
            SET token=NULL
            WHERE id=?
            """,
            (uid(),),
        )

    return jsonify(ok=True)


@app.get("/api/session")
@auth_required
def current_session():

    return jsonify(
        user={
            "id": uid(),
            "username": g.user["username"],
            "display_name": g.user["display_name"],
        },
        version=VERSION,
    )


# =============================================
# Статусы и присутствие
# =============================================

def presence_is_online(value):

    if not value:
        return False

    try:
        raw = str(value).strip()

        raw = raw.replace(
            "Z",
            "+00:00",
        )

        raw = re.sub(
            r"([+-]\d{2})$",
            r"\1:00",
            raw,
        )

        stamp = datetime.fromisoformat(
            raw.replace(" ", "T")
        )

        if stamp.tzinfo is None:
            stamp = stamp.replace(
                tzinfo=timezone.utc
            )

        age = (
            datetime.now(timezone.utc)
            - stamp.astimezone(timezone.utc)
        ).total_seconds()

        return 0 <= age < 60

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return False


def format_person(person):

    own = person["id"] == uid()

    visible = bool(
        person.pop("privacy_online", True)
    )

    if not visible and not own:

        person["last_seen"] = None
        person["is_online"] = False

    else:

        person["is_online"] = (
            own
            or presence_is_online(
                person.get("last_seen")
            )
        )

    if (
        not own
        and not g.user["show_custom_statuses"]
    ):
        person["online_text"] = ""
        person["offline_text"] = ""

    return person


@app.post("/api/presence")
@auth_required
def presence():

    now = utc_now()

    with transaction() as connection:

        connection.execute(
            """
            UPDATE users
            SET last_seen=?
            WHERE id=?
            """,
            (now, uid()),
        )

        connection.execute(
            """
            UPDATE sessions
            SET last_active=?
            WHERE token=?
            """,
            (now, g.token),
        )

    return jsonify(
        last_seen=now,
        is_online=True,
    )


# =============================================
# Список пользователей
# =============================================

@app.get("/api/users")
@auth_required
def users():

    current = uid()

    query = request.args.get(
        "q",
        "",
    ).strip()[:100]

    before = safe_int(
        request.args.get("before"),
        9223372036854775807,
    )

    before = min(
        max(1, before),
        9223372036854775807,
    )

    sql = """
        SELECT
            u.id,
            u.username,
            u.display_name,
            u.status,

            u.online_text,
            u.offline_text,

            u.online_color,
            u.offline_color,

            u.last_seen,
            u.privacy_online,

            u.avatar_data

        FROM users u

        WHERE u.id<>?
        AND u.id<?

        AND NOT EXISTS(
            SELECT 1
            FROM user_blocks b

            WHERE (
                b.blocker_id=?
                AND b.blocked_id=u.id
            )
            OR (
                b.blocked_id=?
                AND b.blocker_id=u.id
            )
        )
    """

    params = [
        current,
        before,
        current,
        current,
    ]

    if query:

        pattern = (
            query.replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
        )

        sql += """
            AND (
                LOWER(u.username)
                    LIKE LOWER(?) ESCAPE '!'

                OR

                LOWER(u.display_name)
                    LIKE LOWER(?) ESCAPE '!'
            )
        """

        params.extend([
            f"%{pattern}%",
            f"%{pattern}%",
        ])

    sql += """
        ORDER BY u.id DESC
        LIMIT 201
    """

    rows = many(sql, params)

    return jsonify(
        users=[
            format_person(row)
            for row in rows[:200]
        ],
        has_more=len(rows) > 200,
    )


# =============================================
# Список диалогов
# =============================================

@app.get("/api/chats")
@auth_required
def chats():

    current = uid()

    rows = many(
        """
        WITH visible AS (

            SELECT

                m.id,
                m.sender_id,
                m.receiver_id,
                m.body,
                m.created_at,
                m.read_at,

                CASE
                    WHEN m.sender_id=?
                    THEN m.receiver_id
                    ELSE m.sender_id
                END AS peer_id

            FROM messages m

            WHERE (
                m.sender_id=?
                OR m.receiver_id=?
            )

            AND m.sender_id<>m.receiver_id

            AND NOT EXISTS(
                SELECT 1

                FROM hidden_messages h

                WHERE h.user_id=?
                AND h.message_id=m.id
            )
        ),

        grouped AS (

            SELECT
                peer_id,
                MAX(id) AS last_id,

                SUM(
                    CASE
                        WHEN receiver_id=?
                        AND read_at IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS unread_count

            FROM visible

            GROUP BY peer_id
        )

        SELECT
            u.id,
            u.username,
            u.display_name,
            u.status,

            u.online_text,
            u.offline_text,

            u.online_color,
            u.offline_color,

            u.last_seen,
            u.privacy_online,
            u.avatar_data,

            m.id AS last_id,

            m.body AS last_body,

            m.sender_id AS last_sender,

            m.created_at AS last_at,

            m.edited_at AS last_edited,

            g.unread_count,

            a.kind AS last_kind,

            a.filename AS last_filename,

            COALESCE(s.pinned,0) AS pinned,

            COALESCE(s.pinned_at,0) AS pinned_at,

            COALESCE(s.archived,0) AS archived,

            COALESCE(s.muted,0) AS muted,

            COALESCE(s.alias,'') AS alias,

            COALESCE(d.body,'') AS draft,

            COALESCE(d.revision,0) AS draft_revision

        FROM grouped g

        JOIN users u
            ON u.id=g.peer_id

        JOIN messages m
            ON m.id=g.last_id

        LEFT JOIN attachments a
            ON a.message_id=m.id

        LEFT JOIN chat_settings s
            ON s.user_id=?
            AND s.peer_id=u.id

        LEFT JOIN chat_drafts d
            ON d.user_id=?
            AND d.peer_id=u.id

        WHERE NOT EXISTS(

            SELECT 1

            FROM user_blocks b

            WHERE (
                b.blocker_id=?
                AND b.blocked_id=u.id
            )

            OR (
                b.blocked_id=?
                AND b.blocker_id=u.id
            )
        )

        ORDER BY

            COALESCE(s.pinned,0) DESC,

            COALESCE(s.pinned_at,0) DESC,

            m.id DESC

        LIMIT 500
        """,
        (
            current,
            current,
            current,
            current,
            current,
            current,
            current,
            current,
            current,
        ),
    )

    for person in rows:

        format_person(person)

        if not person["last_body"]:

            labels = {
                "image": "📷 Фотография",
                "audio": "🎙 Голосовое сообщение",
                "video": "🎬 Видео",
                "file": "📎 Файл",
            }

            person["last_body"] = labels.get(
                person["last_kind"],
                "",
            )

            filename = person.get(
                "last_filename"
            ) or ""

            if filename.startswith("circle-"):
                person["last_body"] = (
                    "⭕ Видеосообщение"
                )

    saved = one(
        """
        SELECT
            m.id,
            m.body,
            m.created_at,
            a.kind

        FROM messages m

        LEFT JOIN attachments a
            ON a.message_id=m.id

        WHERE m.sender_id=?
        AND m.receiver_id=?

        AND NOT EXISTS(
            SELECT 1
            FROM hidden_messages h

            WHERE h.user_id=?
            AND h.message_id=m.id
        )

        ORDER BY m.id DESC

        LIMIT 1
        """,
        (
            current,
            current,
            current,
        ),
    )

    return jsonify(
        chats=rows,
        saved=saved,
    )


# =============================================
# Профили
# =============================================

PROFILE_COLUMNS = """
    id,
    username,
    display_name,
    status,
    bio,
    created_at,
    online_text,
    offline_text,
    online_color,
    offline_color,
    last_seen,
    privacy_online,
    avatar_data,
    cover_data,
    avatar_ring_color,
    avatar_ring_opacity,
    avatar_ring_width
"""


def get_profile_data(user_id):

    columns = PROFILE_COLUMNS

    if user_id == uid():

        columns += """
            ,show_custom_statuses
            ,animations_enabled
            ,animations_config
            ,receipt_read_color
            ,privacy_typing
            ,privacy_receipts
            ,notification_preview
        """

    person = one(
        f"""
        SELECT {columns}
        FROM users
        WHERE id=?
        """,
        (user_id,),
    )

    if not person:
        return None

    own = user_id == uid()

    privacy_online = person["privacy_online"]

    format_person(person)

    if own:
        person["privacy_online"] = bool(
            privacy_online
        )

    mine = one(
        """
        SELECT 1 FROM user_blocks

        WHERE blocker_id=?
        AND blocked_id=?
        """,
        (
            uid(),
            user_id,
        ),
    )

    theirs = one(
        """
        SELECT 1 FROM user_blocks

        WHERE blocker_id=?
        AND blocked_id=?
        """,
        (
            user_id,
            uid(),
        ),
    )

    person["blocked_by_me"] = bool(mine)
    person["blocked_me"] = bool(theirs)

    if (mine or theirs) and not own:

        person["is_online"] = False
        person["last_seen"] = None
        person["online_text"] = ""
        person["offline_text"] = ""
        person["bio"] = ""
        person["cover_data"] = ""
        person["avatar_data"] = ""
        person["status"] = ""

    return person


@app.get("/api/profile/<int:user_id>")
@auth_required
def profile(user_id):

    person = get_profile_data(user_id)

    if not person:
        return error(
            "Пользователь не найден",
            404,
        )

    return jsonify(profile=person)


ANIMATION_KEYS = {
    "chat_selection",
    "screen_transitions",
    "tab_transitions",
    "message_appearance",
    "message_delete",
    "windows",
    "button_effects",
    "branding",
    "unread",
    "loading",
    "recording",
    "media_playback",
}


IMAGE_PATTERN = re.compile(
    r"^data:image/(?:png|jpeg|webp);"
    r"base64,[A-Za-z0-9+/=]+$"
)


@app.put("/api/me")
@auth_required
def update_me():

    if not rate_ok(
        f"profile:{uid()}",
        20,
        60,
    ):
        return too_many()

    data = payload()

    current = get_profile_data(uid())

    if not data:
        return error("Нет данных для сохранения")

    def field(key, default=""):

        return data.get(
            key,
            current.get(key, default),
        )

    display_name = clean_text(
        field("display_name")
    )

    status = clean_text(
        field("status")
    )

    bio = field("bio")

    if not isinstance(bio, str):
        return error("Некорректное описание")

    bio = bio.strip()

    online_text = clean_text(
        field("online_text")
    )

    offline_text = clean_text(
        field("offline_text")
    )

    if len(display_name) > 32:
        return error("Имя — до 32 символов")

    if len(status) > 60:
        return error("Подпись — до 60 символов")

    if len(bio) > 300:
        return error("Описание — до 300 символов")

    if max(
        len(online_text),
        len(offline_text),
    ) > 32:
        return error("Статус — до 32 символов")

    avatar = field("avatar_data")
    cover = field("cover_data")

    for image, limit in (
        (avatar, 200000),
        (cover, 800000),
    ):

        if not isinstance(image, str):
            return error("Некорректное изображение")

        if image and (
            len(image) > limit
            or not IMAGE_PATTERN.fullmatch(image)
        ):
            return error(
                "Неверный формат или размер изображения"
            )

    animation_config = field(
        "animations_config",
        {},
    )

    if isinstance(animation_config, str):

        try:
            animation_config = json.loads(
                animation_config
            )
        except ValueError:
            animation_config = {}

    if not isinstance(animation_config, dict):
        animation_config = {}

    animation_config = {
        key: bool(
            animation_config.get(key, False)
        )
        for key in ANIMATION_KEYS
    }

    values = (
        display_name,
        status,
        bio,
        online_text,
        offline_text,

        valid_color(
            field("online_color"),
            "#62dfa0",
        ),

        valid_color(
            field("offline_color"),
            "#a69bbd",
        ),

        bool(
            field("show_custom_statuses", True)
        ),

        avatar,
        cover,

        valid_color(
            field("avatar_ring_color"),
            "#8064bd",
        ),

        clamp(
            field("avatar_ring_opacity"),
            0,
            1,
            1,
        ),

        int(
            clamp(
                field("avatar_ring_width"),
                0,
                12,
                5,
            )
        ),

        bool(
            field("animations_enabled", True)
        ),

        json.dumps(
            animation_config,
            separators=(",", ":"),
        ),

        valid_color(
            field("receipt_read_color"),
            "#c6a8ff",
        ),

        utc_now(),

        uid(),
    )

    with transaction() as connection:

        connection.execute(
            """
            UPDATE users SET

                display_name=?,
                status=?,
                bio=?,

                online_text=?,
                offline_text=?,

                online_color=?,
                offline_color=?,

                show_custom_statuses=?,

                avatar_data=?,
                cover_data=?,

                avatar_ring_color=?,
                avatar_ring_opacity=?,
                avatar_ring_width=?,

                animations_enabled=?,
                animations_config=?,

                receipt_read_color=?,

                profile_updated_at=?

            WHERE id=?
            """,
            values,
        )

    return jsonify(
        profile=get_profile_data(uid())
    )


# =============================================
# Блокировки
# =============================================

@app.route(
    "/api/block/<int:peer>",
    methods=["GET", "POST", "DELETE"],
)
@auth_required
def manage_block(peer):

    current = uid()

    if peer == current:
        return error(
            "Нельзя заблокировать себя"
        )

    if not one(
        "SELECT id FROM users WHERE id=?",
        (peer,),
    ):
        return error(
            "Пользователь не найден",
            404,
        )

    if request.method == "GET":

        mine = one(
            """
            SELECT 1 FROM user_blocks
            WHERE blocker_id=? AND blocked_id=?
            """,
            (current, peer),
        )

        theirs = one(
            """
            SELECT 1 FROM user_blocks
            WHERE blocker_id=? AND blocked_id=?
            """,
            (peer, current),
        )

        return jsonify(
            blocked_by_me=bool(mine),
            blocked_me=bool(theirs),
            blocked=bool(mine or theirs),
        )

    with transaction() as connection:

        if request.method == "POST":

            connection.execute(
                """
                INSERT INTO user_blocks(
                    blocker_id,
                    blocked_id
                )
                VALUES(?,?)

                ON CONFLICT DO NOTHING
                """,
                (
                    current,
                    peer,
                ),
            )

            connection.execute(
                """
                DELETE FROM chat_typing

                WHERE (
                    sender_id=?
                    AND receiver_id=?
                )
                OR (
                    sender_id=?
                    AND receiver_id=?
                )
                """,
                (
                    current,
                    peer,
                    peer,
                    current,
                ),
            )

        else:

            connection.execute(
                """
                DELETE FROM user_blocks

                WHERE blocker_id=?
                AND blocked_id=?
                """,
                (
                    current,
                    peer,
                ),
            )

    return jsonify(
        ok=True,
        blocked=blocked(current, peer),
    )


@app.get("/api/blocks")
@auth_required
def blocked_users():

    rows = many(
        """
        SELECT

            u.id,
            u.username,
            u.display_name,

            b.created_at AS blocked_at

        FROM user_blocks b

        JOIN users u
            ON u.id=b.blocked_id

        WHERE b.blocker_id=?

        ORDER BY b.created_at DESC
        """,
        (uid(),),
    )

    return jsonify(users=rows)


# =============================================
# Работа с сообщениями
# =============================================

MESSAGE_FIELDS = """
    m.id,
    m.sender_id,
    m.receiver_id,
    m.body,
    m.created_at,
    m.client_id,
    m.delivered_at,
    m.read_at,
    m.edited_at,
    m.reply_to,
    m.forwarded_from
"""


def message_by_client(current, client_id):

    if not client_id:
        return None

    return one(
        f"""
        SELECT {MESSAGE_FIELDS}

        FROM messages m

        WHERE m.sender_id=?
        AND m.client_id=?
        """,
        (
            current,
            client_id,
        ),
    )


def message_by_id(mid):

    return one(
        f"""
        SELECT {MESSAGE_FIELDS}

        FROM messages m

        WHERE m.id=?
        """,
        (mid,),
    )


def render_messages(rows, current):

    if not rows:
        return []

    rows = add_message_features(
        rows,
        current,
    )

    reply_ids = list({
        row["reply_to"]
        for row in rows
        if row.get("reply_to")
    })

    reply_map = {}

    if reply_ids:

        marks = ",".join(
            "?" for _ in reply_ids
        )

        replies = many(
            f"""
            SELECT

                m.id,
                m.sender_id,
                m.receiver_id,
                m.body,

                a.kind

            FROM messages m

            LEFT JOIN attachments a
                ON a.message_id=m.id

            WHERE m.id IN ({marks})

            AND (
                m.sender_id=?
                OR m.receiver_id=?
            )

            AND NOT EXISTS(
                SELECT 1

                FROM hidden_messages h

                WHERE h.message_id=m.id
                AND h.user_id=?
            )
            """,
            [
                *reply_ids,
                current,
                current,
                current,
            ],
        )

        reply_map = {
            row["id"]: row
            for row in replies
        }

    for message in rows:

        original = reply_map.get(
            message.get("reply_to")
        )

        if original:

            original_pair = {
                original["sender_id"],
                original["receiver_id"],
            }

            message_pair = {
                message["sender_id"],
                message["receiver_id"],
            }

            if original_pair != message_pair:
                original = None

        if original:

            message["reply"] = {
                "id": original["id"],
                "sender_id": original["sender_id"],
                "body": original["body"][:180],
                "kind": original["kind"],
            }

        else:

            message["reply"] = None

    return rows


def peer_exists(peer):

    return bool(
        one(
            """
            SELECT id FROM users
            WHERE id=?
            """,
            (peer,),
        )
    )


def chat_cursor(current, peer):

    result = one(
        """
        SELECT COALESCE(MAX(id),0) AS cursor

        FROM chat_events

        WHERE user_id=?
        AND peer_id=?
        """,
        (
            current,
            peer,
        ),
    )

    return int(result["cursor"])


# =============================================
# История сообщений с пагинацией
# =============================================

@app.get("/api/messages/<int:peer>")
@auth_required
def get_messages(peer):

    current = uid()

    if blocked(current, peer):
        return error(
            "Переписка недоступна",
            403,
        )

    if not peer_exists(peer):
        return error(
            "Пользователь не найден",
            404,
        )

    limit = safe_int(
        request.args.get("limit"),
        60,
    )

    limit = min(100, max(1, limit))

    before = safe_int(
        request.args.get("before"),
        0,
    )

    after = safe_int(
        request.args.get("after"),
        0,
    )

    if (
        before < 0
        or after < 0
        or before > 9223372036854775807
        or after > 9223372036854775807
        or (before and after)
    ):
        return error(
            "Некорректный диапазон сообщений"
        )

    cursor = chat_cursor(current, peer)

    sql = f"""
        SELECT {MESSAGE_FIELDS}

        FROM messages m

        WHERE (
            (
                m.sender_id=?
                AND m.receiver_id=?
            )
            OR (
                m.sender_id=?
                AND m.receiver_id=?
            )
        )

        AND NOT EXISTS(
            SELECT 1

            FROM hidden_messages h

            WHERE h.message_id=m.id
            AND h.user_id=?
        )
    """

    params = [
        current,
        peer,
        peer,
        current,
        current,
    ]

    if before:

        sql += " AND m.id<?"
        params.append(before)

    if after:

        sql += " AND m.id>?"
        params.append(after)

    if after:
        sql += " ORDER BY m.id ASC"
    else:
        sql += " ORDER BY m.id DESC"

    sql += " LIMIT ?"

    params.append(limit + 1)

    rows = many(sql, params)

    has_more = len(rows) > limit

    rows = rows[:limit]

    if not after:
        rows.reverse()

    undelivered = [
        row["id"]
        for row in rows
        if (
            row["receiver_id"] == current
            and row["sender_id"] != current
            and not row["delivered_at"]
        )
    ]

    if undelivered:

        marks = ",".join(
            "?" for _ in undelivered
        )

        stamp = utc_now()

        with transaction() as connection:

            connection.execute(
                f"""
                UPDATE messages

                SET delivered_at=?

                WHERE id IN ({marks})

                AND receiver_id=?
                AND delivered_at IS NULL
                """,
                [
                    stamp,
                    *undelivered,
                    current,
                ],
            )

            event(
                peer,
                current,
                None,
                "delivery",
            )

        undelivered_ids = set(undelivered)

        for row in rows:

            if row["id"] in undelivered_ids:
                row["delivered_at"] = stamp

    peer_settings = one(
        """
        SELECT privacy_receipts
        FROM users
        WHERE id=?
        """,
        (peer,),
    )

    if (
        peer != current
        and not peer_settings["privacy_receipts"]
    ):

        for row in rows:

            if row["sender_id"] == current:
                row["read_at"] = None

    return jsonify(
        messages=render_messages(
            rows,
            current,
        ),

        has_more=has_more,

        cursor=cursor,

        oldest_id=(
            rows[0]["id"]
            if rows else None
        ),

        newest_id=(
            rows[-1]["id"]
            if rows else None
        ),
    )


# =============================================
# Отправка сообщения
# =============================================

@app.post("/api/messages")
@auth_required
def send_message():

    current = uid()
    data = payload()

    peer = data.get("receiver_id")
    body = data.get("body")

    client_id = data.get("client_id")
    reply_to = data.get("reply_to")

    if type(peer) is not int or not (
        1 <= peer <= 2147483647
    ):
        return error(
            "Некорректный собеседник"
        )

    if not isinstance(body, str):
        return error(
            "Неверный текст сообщения"
        )

    body = body.strip()

    if not 1 <= len(body) <= MAX_MESSAGE_LENGTH:
        return error(
            "Сообщение должно содержать от 1 до 2000 символов"
        )

    if client_id is not None:

        if (
            not isinstance(client_id, str)
            or not 1 <= len(client_id) <= 64
        ):
            return error(
                "Некорректный идентификатор сообщения"
            )

    if blocked(current, peer):
        return error(
            "Переписка заблокирована",
            403,
        )

    if not peer_exists(peer):
        return error(
            "Пользователь не найден",
            404,
        )

    def duplicate_response(existing):

        if (
            existing["receiver_id"] != peer
            or existing["body"] != body
            or existing.get("reply_to") != reply_to
        ):
            return error(
                "Идентификатор уже используется",
                409,
            )

        return jsonify(
            ok=True,
            duplicate=True,
            message=render_messages(
                [existing],
                current,
            )[0],
        )

    previous = message_by_client(
        current,
        client_id,
    )

    if previous:
        return duplicate_response(previous)

    if not rate_ok(
        f"message:{current}",
        30,
        10,
    ):
        return too_many()

    if reply_to is not None:

        if type(reply_to) is not int:
            return error(
                "Некорректный ответ"
            )

        original = one(
            """
            SELECT m.id

            FROM messages m

            WHERE m.id=?

            AND (
                (
                    m.sender_id=?
                    AND m.receiver_id=?
                )
                OR (
                    m.sender_id=?
                    AND m.receiver_id=?
                )
            )

            AND NOT EXISTS(
                SELECT 1 FROM hidden_messages h

                WHERE h.user_id=?
                AND h.message_id=m.id
            )
            """,
            (
                reply_to,
                current,
                peer,
                peer,
                current,
                current,
            ),
        )

        if not original:
            return error(
                "Исходное сообщение недоступно",
                404,
            )

    stamp = utc_now()

    try:

        with transaction() as connection:

            mid = insert_id(
                """
                INSERT INTO messages(

                    sender_id,
                    receiver_id,

                    body,
                    client_id,

                    reply_to,

                    delivered_at,
                    read_at

                )

                VALUES(?,?,?,?,?,?,?)
                """,
                (
                    current,
                    peer,
                    body,
                    client_id,
                    reply_to,

                    stamp if current == peer else None,
                    stamp if current == peer else None,
                ),
            )

            connection.execute(
                """
                DELETE FROM chat_typing

                WHERE sender_id=?
                AND receiver_id=?
                """,
                (
                    current,
                    peer,
                ),
            )

            # Удаляем только тот черновик,
            # который совпадает с отправленным текстом.

            connection.execute(
                """
                UPDATE chat_drafts

                SET body='',
                    revision=revision+1,
                    updated_at=?

                WHERE user_id=?
                AND peer_id=?
                AND body=?
                """,
                (
                    int(time.time() * 1000),
                    current,
                    peer,
                    body,
                ),
            )

            conversation_event(
                current,
                peer,
                mid,
                "message",
            )

            message = message_by_id(mid)

    except DB_ERRORS:

        previous = message_by_client(
            current,
            client_id,
        )

        if previous:
            return duplicate_response(previous)

        return error(
            "Не удалось сохранить сообщение",
            409,
        )

    return jsonify(
        ok=True,

        message=render_messages(
            [message],
            current,
        )[0],
    ), 201


# =============================================
# Прочтение сообщений
# =============================================

@app.post("/api/messages/<int:peer>/read")
@auth_required
def mark_read(peer):

    current = uid()

    if blocked(current, peer):
        return error(
            "Переписка недоступна",
            403,
        )

    if not peer_exists(peer):
        return error(
            "Пользователь не найден",
            404,
        )

    data = payload()

    up_to = data.get("up_to")

    if up_to is not None and (
        type(up_to) is not int
        or not 1 <= up_to <= 9223372036854775807
    ):
        return error(
            "Некорректный номер сообщения"
        )

    stamp = utc_now()

    sql = """
        UPDATE messages

        SET read_at=?,

            delivered_at=COALESCE(
                delivered_at,?
            )

        WHERE sender_id=?
        AND receiver_id=?

        AND read_at IS NULL
    """

    params = [
        stamp,
        stamp,
        peer,
        current,
    ]

    if up_to is not None:

        sql += " AND id<=?"

        params.append(up_to)

    with transaction() as connection:

        result = connection.execute(
            sql,
            params,
        )

        changed = result.rowcount

        if changed:

            event(
                current,
                peer,
                None,
                "read_local",
            )

            if (
                peer != current
                and g.user["privacy_receipts"]
            ):
                event(
                    peer,
                    current,
                    None,
                    "read",
                )

    return jsonify(
        ok=True,
        changed=changed,
        read_at=stamp,
    )


# =============================================
# Редактирование сообщений
# =============================================

@app.patch("/api/messages/<int:mid>")
@auth_required
def edit_message(mid):

    current = uid()

    if not rate_ok(
        f"edit:{current}",
        30,
        60,
    ):
        return too_many()

    body = payload().get("body")

    if not isinstance(body, str):
        return error(
            "Некорректный текст"
        )

    body = body.strip()

    if not 1 <= len(body) <= MAX_MESSAGE_LENGTH:
        return error(
            "Текст должен содержать от 1 до 2000 символов"
        )

    message = one(
        """
        SELECT id,sender_id,receiver_id,body

        FROM messages

        WHERE id=?
        AND sender_id=?
        """,
        (
            mid,
            current,
        ),
    )

    if not message:
        return error(
            "Сообщение недоступно",
            404,
        )

    peer = message["receiver_id"]

    if blocked(current, peer):
        return error(
            "Переписка недоступна",
            403,
        )

    if body == message["body"]:
        return jsonify(
            ok=True,
            changed=False,
        )

    edited_at = utc_now()

    with transaction() as connection:

        result = connection.execute(
            """
            UPDATE messages

            SET body=?,
                edited_at=?

            WHERE id=?
            AND sender_id=?
            """,
            (
                body,
                edited_at,
                mid,
                current,
            ),
        )

        if result.rowcount != 1:
            return error(
                "Сообщение уже удалено",
                404,
            )

        conversation_event(
            current,
            peer,
            mid,
            "edit",
        )

    return jsonify(
        ok=True,
        changed=True,
        body=body,
        edited_at=edited_at,
    )


# =============================================
# Удаление сообщений
# =============================================

@app.delete("/api/messages/<int:mid>")
@auth_required
def delete_message(mid):

    current = uid()

    message = one(
        """
        SELECT id,sender_id,receiver_id

        FROM messages

        WHERE id=?
        AND sender_id=?
        """,
        (
            mid,
            current,
        ),
    )

    if not message:
        return error(
            "Сообщение недоступно",
            404,
        )

    files = many(
        """
        SELECT storage_name
        FROM attachments

        WHERE message_id=?
        """,
        (mid,),
    )

    with transaction() as connection:

        result = connection.execute(
            """
            DELETE FROM messages

            WHERE id=?
            AND sender_id=?
            """,
            (
                mid,
                current,
            ),
        )

        if result.rowcount == 1:

            conversation_event(
                current,
                message["receiver_id"],
                mid,
                "delete",
            )

    if result.rowcount == 1:
        delete_media_files(files)

    return jsonify(ok=True)


# =============================================
# Синхронизация изменений диалога
# =============================================

@app.get("/api/chats/<int:peer>/events")
@auth_required
def chat_events(peer):

    current = uid()

    if blocked(current, peer):
        return error(
            "Чат недоступен",
            403,
        )

    if not peer_exists(peer):
        return error(
            "Чат не найден",
            404,
        )

    after = safe_int(
        request.args.get("after"),
        0,
    )

    if not 0 <= after <= 9223372036854775807:
        return error(
            "Некорректный курсор"
        )

    rows = many(
        """
        SELECT

            id,
            message_id,
            event_type,
            created_at

        FROM chat_events

        WHERE user_id=?
        AND peer_id=?
        AND id>?

        ORDER BY id ASC

        LIMIT 101
        """,
        (
            current,
            peer,
            after,
        ),
    )

    has_more = len(rows) > 100

    rows = rows[:100]

    changed_ids = {
        row["message_id"]

        for row in rows

        if row["message_id"] is not None

        and row["event_type"] in {
            "message",
            "edit",
            "reaction",
            "favorite",
        }
    }

    messages = []

    if changed_ids:

        marks = ",".join(
            "?" for _ in changed_ids
        )

        messages = many(
            f"""
            SELECT {MESSAGE_FIELDS}

            FROM messages m

            WHERE m.id IN ({marks})

            AND (
                (
                    m.sender_id=?
                    AND m.receiver_id=?
                )
                OR (
                    m.sender_id=?
                    AND m.receiver_id=?
                )
            )

            AND NOT EXISTS(
                SELECT 1

                FROM hidden_messages h

                WHERE h.user_id=?
                AND h.message_id=m.id
            )

            ORDER BY m.id ASC
            """,
            [
                *changed_ids,
                current,
                peer,
                peer,
                current,
                current,
            ],
        )

    settings = one(
        """
        SELECT privacy_receipts
        FROM users
        WHERE id=?
        """,
        (peer,),
    )

    if (
        peer != current
        and not settings["privacy_receipts"]
    ):

        for message in messages:

            if message["sender_id"] == current:
                message["read_at"] = None

    return jsonify(
        events=rows,

        messages=render_messages(
            messages,
            current,
        ),

        cursor=(
            rows[-1]["id"]
            if rows else after
        ),

        has_more=has_more,

        refresh_receipts=any(
            item["event_type"] in {
                "read",
                "delivery",
            }
            for item in rows
        ),
    )


# =============================================
# Уведомления
# =============================================

@app.get("/api/notifications")
@auth_required
def notifications():

    current = uid()

    after_raw = request.args.get("after")

    maximum = one(
        """
        SELECT COALESCE(MAX(id),0) AS cursor

        FROM messages

        WHERE receiver_id=?
        """,
        (current,),
    )

    upper = int(maximum["cursor"])

    if after_raw is None:
        return jsonify(
            cursor=upper,
            notifications=[],
        )

    after = safe_int(after_raw, -1)

    if not 0 <= after <= 9223372036854775807:
        return error(
            "Некорректный курсор"
        )

    rows = many(
        """
        SELECT

            m.id,
            m.sender_id,
            m.body,
            m.created_at,

            u.username,
            u.display_name,

            a.kind,

            s.alias

        FROM messages m

        JOIN users u
            ON u.id=m.sender_id

        LEFT JOIN attachments a
            ON a.message_id=m.id

        LEFT JOIN chat_settings s

            ON s.user_id=?
            AND s.peer_id=m.sender_id

        WHERE m.receiver_id=?

        AND m.sender_id<>?

        AND m.id>?
        AND m.id<=?

        AND m.read_at IS NULL

        AND COALESCE(s.muted,0)=0

        AND NOT EXISTS(
            SELECT 1 FROM user_blocks b

            WHERE (
                b.blocker_id=?
                AND b.blocked_id=m.sender_id
            )

            OR (
                b.blocked_id=?
                AND b.blocker_id=m.sender_id
            )
        )

        AND NOT EXISTS(
            SELECT 1 FROM hidden_messages h

            WHERE h.user_id=?
            AND h.message_id=m.id
        )

        ORDER BY m.id ASC

        LIMIT 51
        """,
        (
            current,
            current,
            current,
            after,
            upper,
            current,
            current,
            current,
        ),
    )

    more = len(rows) > 50

    rows = rows[:50]

    if rows:

        ids = [
            item["id"]
            for item in rows
        ]

        marks = ",".join(
            "?" for _ in ids
        )

        with transaction() as connection:

            result = connection.execute(
                f"""
                UPDATE messages

                SET delivered_at=?

                WHERE receiver_id=?

                AND id IN ({marks})

                AND delivered_at IS NULL
                """,
                [
                    utc_now(),
                    current,
                    *ids,
                ],
            )

            if result.rowcount:

                for sender in {
                    item["sender_id"]
                    for item in rows
                }:

                    event(
                        sender,
                        current,
                        None,
                        "delivery",
                    )

    for item in rows:

        if item.get("alias"):
            item["display_name"] = item["alias"]

        if not g.user["notification_preview"]:

            item["body"] = "Новое сообщение"
            item["kind"] = None

    return jsonify(
        cursor=(
            rows[-1]["id"]
            if more
            else max(after, upper)
        ),

        notifications=rows,

        has_more=more,
    )


# =============================================
# ZERO Theme Studio
# =============================================

THEME_COLORS = {
    "a1",
    "a2",
    "tx",
    "mtx",
    "other",
    "bg1",
    "bg2",
    "bar",
    "side1",
    "side2",
    "voiceIn",
    "voiceOut",
    "surface",
    "panel",
    "input",
    "menu",
    "line",
    "icon",
    "statusOn",
    "statusOff",
    "reply",
}


THEME_NUMBERS = {
    "bubOp": (0.3, 1, 1),
    "angle": (0, 360, 135),
    "dim": (0, 0.8, 0.35),
    "radius": (10, 30, 19),
    "msgWidth": (65, 96, 82),
    "fontScale": (0.85, 1.2, 1),
    "surfaceOpacity": (0.65, 1, 1),
    "bgBlur": (0, 24, 0),
}


def clean_theme(raw):

    if not isinstance(raw, dict):
        return None

    result = {}

    for key in THEME_COLORS:

        color = valid_color(
            raw.get(key),
            None,
        )

        if color:
            result[key] = color

    for key, limits in THEME_NUMBERS.items():

        result[key] = clamp(
            raw.get(key),
            *limits,
        )

    result["angle"] = int(
        round(result["angle"])
    )

    result["bgMode"] = (
        raw.get("bgMode")
        if raw.get("bgMode") in (
            "default",
            "solid",
            "gradient",
            "image",
        )
        else "default"
    )

    result["sideMode"] = (
        raw.get("sideMode")
        if raw.get("sideMode") in (
            "default",
            "solid",
            "gradient",
        )
        else "default"
    )

    result["barOn"] = (
        raw.get("barOn") is True
    )

    result["sideAttach"] = (
        raw.get("sideAttach") is not False
    )

    result["animations"] = (
        raw.get("animations") is not False
    )

    for key in ("img", "sideImg"):

        image = raw.get(key, "")

        if (
            isinstance(image, str)
            and len(image) <= 700000
            and IMAGE_PATTERN.fullmatch(image)
        ):
            result[key] = image

        else:
            result[key] = ""

    if (
        result["bgMode"] == "image"
        and not result["img"]
    ):
        result["bgMode"] = "default"

    return result


def clean_theme_state(raw):

    if (
        not isinstance(raw, dict)
        or set(raw) - {"g", "c", "s"}
    ):
        return None

    result = {
        "g": None,
        "c": {},
        "s": [],
    }

    if raw.get("g") is not None:

        theme = clean_theme(raw["g"])

        if theme is None:
            return None

        result["g"] = theme

    chats = raw.get("c", {})

    if (
        not isinstance(chats, dict)
        or len(chats) > 500
    ):
        return None

    for peer, raw_theme in chats.items():

        if (
            not peer.isascii()
            or not peer.isdigit()
            or len(peer) > 20
        ):
            return None

        theme = clean_theme(raw_theme)

        if theme is None:
            return None

        result["c"][peer] = theme

    saved = raw.get("s", [])

    if (
        not isinstance(saved, list)
        or len(saved) > 30
    ):
        return None

    for item in saved:

        if not isinstance(item, dict):
            return None

        theme = clean_theme(
            item.get("t")
        )

        if theme is None:
            return None

        result["s"].append({
            "id": str(
                item.get("id", "")
            )[:40],

            "n": str(
                item.get("n", "Тема")
            )[:40],

            "t": theme,
        })

    return result


@app.get("/api/theme")
@auth_required
def get_theme():

    row = one(
        """
        SELECT theme_data,theme_revision
        FROM users
        WHERE id=?
        """,
        (uid(),),
    )

    raw = row["theme_data"] or ""

    theme = None

    if raw:

        try:

            theme = clean_theme_state(
                json.loads(raw)
            )

        except (
            TypeError,
            ValueError,
        ):
            theme = None

    return jsonify(
        theme=theme,
        revision=row["theme_revision"],
    )


@app.put("/api/theme")
@auth_required
def save_theme():

    if not rate_ok(
        f"theme:{uid()}",
        30,
        60,
    ):
        return too_many()

    raw = request.get_json(silent=True)

    if not isinstance(raw, dict):
        return error(
            "Некорректная тема"
        )

    revision = request.headers.get(
        "X-Theme-Revision"
    )

    theme = clean_theme_state(raw)

    if theme is None:
        return error(
            "Некорректная структура темы"
        )

    encoded = json.dumps(
        theme,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    if len(encoded.encode("utf-8")) > 20000000:
        return error(
            "Тема превышает 20 МБ",
            413,
        )

    sql = """
        UPDATE users

        SET theme_data=?,
            theme_revision=theme_revision+1

        WHERE id=?
    """

    params = [
        encoded,
        uid(),
    ]

    if revision is not None:

        revision = safe_int(
            revision,
            -1,
        )

        if not 0 <= revision < 2**62:
            return error(
                "Некорректная версия темы"
            )

        sql += " AND theme_revision=?"

        params.append(revision)

    with transaction() as connection:

        result = connection.execute(
            sql,
            params,
        )

        if result.rowcount != 1:
            return error(
                "Тема была изменена на другом устройстве",
                409,
            )

        updated = one(
            """
            SELECT theme_revision
            FROM users
            WHERE id=?
            """,
            (uid(),),
        )

    return jsonify(
        ok=True,
        revision=updated["theme_revision"],
    )


# =============================================
# Подключение остальных модулей
# =============================================

register_features(
    app,
    auth_required,
    rate_ok,
)

register_mail(
    app,
    auth_required,
    rate_ok,
    create_session,
    client_ip,
)

register_media(
    app,
    auth_required,
    rate_ok,
)


# =============================================
# Запуск
# =============================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",

        port=int(
            os.environ.get("PORT", "5000")
        ),

        threaded=True,
        debug=False,
    )

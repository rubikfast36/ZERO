"""
ZERO v0.20 — Aurora
Email verification, registration and password recovery.

SQLite + PostgreSQL.
"""

import os
import re
import ssl
import time
import hmac
import html
import hashlib
import secrets
import smtplib

from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    current_app,
    g,
    jsonify,
    request,
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash,
)

from zero_database import (
    PG,
    DB_ERRORS,
    db,
    one,
    transaction,
    insert_id,
    utc_now,
)


# =============================================
# Основные параметры
# =============================================

CODE_LIFETIME = 10 * 60
CODE_COOLDOWN = 60
MAX_ATTEMPTS = 5

RESET_LIFETIME = 30 * 60
RESET_COOLDOWN = 60

MIN_PASSWORD = 8
MAX_PASSWORD = 200

MIN_USERNAME = 3
MAX_USERNAME = 32

# =============================================
# ZERO Aurora — настройки SMTP
# Совместимость с ZERO v0.19
# =============================================

def env_value(*names, default=""):
    for name in names:
        value = os.environ.get(name)

        if value is not None and value.strip():
            return value.strip()

    return default


SMTP_HOST = env_value(
    "ZERO_SMTP_HOST",
    "SMTP_HOST",
    default="smtp.gmail.com",
)

SMTP_USER = env_value(
    "ZERO_SMTP_USER",
    "SMTP_USER",
)

SMTP_PASSWORD = (
    os.environ.get("ZERO_SMTP_PASSWORD")
    or os.environ.get("SMTP_PASSWORD")
    or ""
)

SMTP_FROM = env_value(
    "ZERO_SMTP_FROM",
    "SMTP_FROM",
    default=SMTP_USER,
)

SMTP_NAME = env_value(
    "ZERO_SMTP_NAME",
    "SMTP_NAME",
    default="ZERO Aurora",
)

try:
    SMTP_PORT = int(
        env_value(
            "ZERO_SMTP_PORT",
            "SMTP_PORT",
            default="465",
        )
    )
except ValueError:
    SMTP_PORT = 0

SMTP_MODE = env_value(
    "ZERO_SMTP_MODE",
    "SMTP_MODE",
    default=(
        "starttls"
        if SMTP_PORT == 587
        else "ssl"
    ),
).lower()

MAIL_SECRET = env_value(
    "ZERO_MAIL_SECRET",
)

PUBLIC_URL = env_value(
    "ZERO_PUBLIC_URL",
    "PUBLIC_URL",
).rstrip("/")


# =============================================
# Форматы данных
# =============================================

USERNAME_PATTERN = re.compile(
    r"^[A-Za-z0-9_]{3,32}$"
)

EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Za-z0-9-]+"
    r"(?:\.[A-Za-z0-9-]+)+$"
)

CODE_PATTERN = re.compile(
    r"^[0-9]{6}$"
)

TOKEN_PATTERN = re.compile(
    r"^[A-Za-z0-9_-]{32,128}$"
)


# =============================================
# Общие функции
# =============================================

def now():
    return int(time.time())


def payload():
    data = request.get_json(
        silent=True
    )

    if not isinstance(data, dict):
        return {}

    return data


def error(text, status=400):
    return jsonify(
        error=text
    ), status


def too_many():
    return error(
        "Слишком много запросов. "
        "Попробуй немного позже.",
        429,
    )


def normalize_email(value):
    if not isinstance(value, str):
        return ""

    return value.strip().lower()


def valid_email(value):
    if not isinstance(value, str):
        return False

    if not 5 <= len(value) <= 254:
        return False

    if not EMAIL_PATTERN.fullmatch(value):
        return False

    local, domain = value.rsplit("@", 1)

    if (
        len(local) > 64
        or local.startswith(".")
        or local.endswith(".")
        or ".." in local
    ):
        return False

    for label in domain.split("."):
        if (
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
        ):
            return False

    return True


def valid_username(value):
    return bool(
        isinstance(value, str)
        and USERNAME_PATTERN.fullmatch(value)
    )


def valid_password(value):
    return (
        isinstance(value, str)
        and MIN_PASSWORD <= len(value) <= MAX_PASSWORD
        and bool(value.strip())
    )


def valid_code(value):
    return bool(
        isinstance(value, str)
        and CODE_PATTERN.fullmatch(value)
    )


def valid_token(value):
    return bool(
        isinstance(value, str)
        and TOKEN_PATTERN.fullmatch(value)
    )


def mail_ready():
    return bool(
        SMTP_HOST
        and SMTP_USER
        and SMTP_PASSWORD
        and SMTP_FROM
        and valid_email(SMTP_FROM)
        and SMTP_MODE in {"ssl", "starttls"}
        and 1 <= SMTP_PORT <= 65535
        and len(MAIL_SECRET) >= 32
    )


def public_url_ready():
    try:
        parts = urlsplit(PUBLIC_URL)

        return bool(
            parts.scheme == "https"
            and parts.hostname
            and not parts.username
            and not parts.password
            and not parts.query
            and not parts.fragment
        )

    except ValueError:
        return False


def mail_unavailable():
    return error(
        "Почтовый сервис временно недоступен.",
        503,
    )


def username_exists(username):
    where = (
        "LOWER(username)=LOWER(?)"
        if PG
        else "username=?"
    )

    return bool(
        one(
            f"""
            SELECT id
            FROM users
            WHERE {where}
            """,
            (username,),
        )
    )


def email_owner(email):
    return one(
        """
        SELECT
            id,
            username,
            email,
            email_verified_at
        FROM users
        WHERE LOWER(email)=?
        """,
        (email,),
    )


# =============================================
# Генерация и проверка кодов
# =============================================

def make_code():
    return f"{secrets.randbelow(1000000):06d}"


def code_digest(
    purpose,
    identity,
    code,
):
    value = (
        f"{purpose}\0"
        f"{identity}\0"
        f"{code}"
    )

    return hmac.new(
        MAIL_SECRET.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def reset_digest(token):
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def make_password(password):
    return generate_password_hash(
        password,
        method="scrypt",
    )


# =============================================
# Отправка электронной почты
# =============================================

def send_email(
    recipient,
    subject,
    plain_text,
    html_text,
):
    if not mail_ready():
        return False

    if not valid_email(recipient):
        return False

    try:
        message = EmailMessage()

        message["From"] = formataddr(
            (
                SMTP_NAME,
                SMTP_FROM,
            )
        )

        message["To"] = recipient
        message["Subject"] = subject

        message.set_content(
            plain_text,
            charset="utf-8",
        )

        message.add_alternative(
            html_text,
            subtype="html",
            charset="utf-8",
        )

        context = ssl.create_default_context()

        if SMTP_MODE == "ssl":
            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                timeout=15,
                context=context,
            ) as smtp:
                smtp.login(
                    SMTP_USER,
                    SMTP_PASSWORD,
                )

                smtp.send_message(message)

        else:
            with smtplib.SMTP(
                SMTP_HOST,
                SMTP_PORT,
                timeout=15,
            ) as smtp:
                smtp.ehlo()

                smtp.starttls(
                    context=context
                )

                smtp.ehlo()

                smtp.login(
                    SMTP_USER,
                    SMTP_PASSWORD,
                )

                smtp.send_message(message)

        return True

    except (
        smtplib.SMTPException,
        OSError,
        ValueError,
    ) as exc:
        current_app.logger.warning(
            "ZERO email delivery failed: %s",
            type(exc).__name__,
        )

        return False


# =============================================
# Дизайн писем ZERO Aurora
# =============================================

def email_template(
    title,
    description,
    code=None,
    button_text=None,
    button_url=None,
    note="",
):
    title = html.escape(title)
    description = html.escape(description)
    note = html.escape(note)

    content = ""

    if code:
        safe_code = html.escape(code)

        content = f"""
        <div style="
            margin:30px 0;
            background:#241d38;
            border:1px solid #493668;
            border-radius:20px;
            padding:24px 12px;
            text-align:center;
        ">
            <div style="
                color:#c5a7ff;
                font-size:34px;
                font-weight:700;
                letter-spacing:8px;
                font-family:monospace;
            ">
                {safe_code}
            </div>
        </div>
        """

    if button_text and button_url:
        safe_url = html.escape(
            button_url,
            quote=True,
        )

        safe_button = html.escape(
            button_text
        )

        content = f"""
        <div style="
            margin:32px 0;
            text-align:center;
        ">
            <a href="{safe_url}"
               style="
                   display:inline-block;
                   padding:16px 28px;
                   border-radius:16px;
                   background:#8961e8;
                   color:#ffffff;
                   text-decoration:none;
                   font-size:16px;
                   font-weight:700;
               ">
                {safe_button}
            </a>
        </div>
        """

    return f"""
    <!doctype html>
    <html lang="ru">
    <head>
        <meta charset="utf-8">
        <meta name="viewport"
              content="width=device-width,
              initial-scale=1">
    </head>

    <body style="
        margin:0;
        padding:24px 12px;
        background:#0e0c16;
        font-family:Arial,sans-serif;
        color:#f6f2ff;
    ">

        <div style="
            max-width:520px;
            margin:0 auto;
            background:#191523;
            border:1px solid #352b49;
            border-radius:28px;
            overflow:hidden;
        ">

            <div style="
                padding:32px 28px;
                background:#241939;
                background-image:linear-gradient(
                    135deg,
                    #36234e,
                    #19152b
                );
            ">

                <div style="
                    font-size:31px;
                    font-weight:800;
                    letter-spacing:5px;
                    color:#d3baff;
                ">
                    ZERO
                </div>

                <div style="
                    font-size:13px;
                    margin-top:6px;
                    letter-spacing:3px;
                    color:#ab91d8;
                ">
                    AURORA
                </div>

            </div>

            <div style="padding:30px 28px;">

                <h1 style="
                    margin:0 0 16px;
                    font-size:24px;
                    line-height:1.3;
                    color:#f8f5ff;
                ">
                    {title}
                </h1>

                <p style="
                    font-size:15px;
                    line-height:1.7;
                    color:#c2b8d6;
                ">
                    {description}
                </p>

                {content}

                <p style="
                    font-size:13px;
                    line-height:1.6;
                    color:#a89abf;
                ">
                    {note}
                </p>

                <div style="
                    height:1px;
                    background:#342b45;
                    margin:28px 0 20px;
                "></div>

                <p style="
                    font-size:12px;
                    line-height:1.6;
                    color:#9184a5;
                ">
                    Никому не сообщайте коды
                    подтверждения и не пересылайте
                    ссылки восстановления.
                </p>

                <p style="
                    font-size:12px;
                    color:#827494;
                    margin-top:20px;
                ">
                    ZERO Messenger · Aurora
                </p>

            </div>

        </div>

    </body>
    </html>
    """


# =============================================
# Письмо регистрации
# =============================================

def send_signup_code(
    email,
    username,
    code,
):
    title = "Добро пожаловать в ZERO!"

    description = (
        f"Привет, {username}! "
        "Введите код в приложении, "
        "чтобы завершить регистрацию."
    )

    note = (
        "Код действует 10 минут. "
        "Если вы не создавали аккаунт, "
        "просто проигнорируйте это письмо."
    )

    plain = (
        f"{title}\n\n"
        f"{description}\n\n"
        f"Код подтверждения: {code}\n\n"
        f"{note}"
    )

    formatted = email_template(
        title=title,
        description=description,
        code=code,
        note=note,
    )

    return send_email(
        email,
        "ZERO — подтверждение регистрации",
        plain,
        formatted,
    )


# =============================================
# Письмо привязки почты
# =============================================

def send_binding_code(
    email,
    code,
):
    title = "Подтверждение электронной почты"

    description = (
        "Введите этот код в ZERO, "
        "чтобы привязать электронную почту "
        "к вашему аккаунту."
    )

    note = (
        "Код действует 10 минут. "
        "Если вы не запрашивали привязку "
        "почты, проигнорируйте письмо."
    )

    plain = (
        f"{description}\n\n"
        f"Код: {code}\n\n"
        f"{note}"
    )

    formatted = email_template(
        title=title,
        description=description,
        code=code,
        note=note,
    )

    return send_email(
        email,
        "ZERO — подтверждение почты",
        plain,
        formatted,
    )


# =============================================
# Письмо восстановления пароля
# =============================================

def send_reset_link(
    email,
    token,
):
    url = (
        f"{PUBLIC_URL}/"
        f"#reset={token}"
    )

    title = "Восстановление пароля"

    description = (
        "Получен запрос на восстановление "
        "доступа к вашему аккаунту ZERO. "
        "Нажмите кнопку ниже, чтобы "
        "установить новый пароль."
    )

    note = (
        "Ссылка действует 30 минут "
        "и может быть использована один раз. "
        "Если вы не запрашивали восстановление, "
        "не переходите по ссылке."
    )

    plain = (
        f"{description}\n\n"
        f"{url}\n\n"
        f"{note}"
    )

    formatted = email_template(
        title=title,
        description=description,
        button_text="Изменить пароль",
        button_url=url,
        note=note,
    )

    return send_email(
        email,
        "ZERO — восстановление пароля",
        plain,
        formatted,
    )


# =============================================
# Почтовые маршруты
# =============================================

def register_mail(
    app,
    auth_required,
    rate_ok,
    create_session,
    client_ip,
):
    api = Blueprint(
        "zero_mail",
        __name__,
    )

    # =========================================
    # Регистрация — отправка кода
    # =========================================

    @api.post("/api/signup/start")
    def signup_start():
        if not mail_ready():
            return mail_unavailable()

        if not rate_ok(
            f"signup-ip:{client_ip()}",
            10,
            600,
        ):
            return too_many()

        data = payload()

        username = data.get(
            "username",
            "",
        )

        if isinstance(username, str):
            username = username.strip()

        email = normalize_email(
            data.get("email")
        )

        password = data.get("password")

        if not valid_username(username):
            return error(
                "Имя пользователя — от 3 до 32 "
                "символов. Используй латинские "
                "буквы, цифры и подчёркивание."
            )

        if not valid_email(email):
            return error(
                "Введи корректную электронную почту"
            )

        if not valid_password(password):
            return error(
                "Пароль должен содержать "
                "от 8 до 200 символов"
            )

        if not rate_ok(
            f"signup-email:{email}",
            5,
            1800,
        ):
            return too_many()

        if username_exists(username):
            return error(
                "Имя пользователя занято",
                409,
            )

        if email_owner(email):
            return error(
                "Эта почта уже используется",
                409,
            )

        stamp = now()

        previous = one(
            """
            SELECT sent_at
            FROM signups
            WHERE email=?
            """,
            (email,),
        )

        if previous:
            remaining = (
                previous["sent_at"]
                + CODE_COOLDOWN
                - stamp
            )

            if remaining > 0:
                return jsonify(
                    error="Код уже отправлен",
                    retry_after=remaining,
                ), 429

        code = make_code()

        # Дополнительный идентификатор
        # текущей попытки регистрации.

        ticket = secrets.token_urlsafe(32)

        digest = code_digest(
            "signup",
            f"{email}:{ticket}",
            code,
        )

        password_hash = make_password(
            password
        )

        with transaction() as connection:
            result = connection.execute(
                """
                INSERT INTO signups(
                    email,
                    username,
                    password_hash,
                    code_hash,
                    attempts,
                    sent_at,
                    expires_at
                )
                VALUES(?,?,?,?,0,?,?)
                ON CONFLICT(email)
                DO UPDATE SET
                    username=excluded.username,
                    password_hash=excluded.password_hash,
                    code_hash=excluded.code_hash,
                    attempts=0,
                    sent_at=excluded.sent_at,
                    expires_at=excluded.expires_at
                WHERE signups.sent_at<=?
                """,
                (
                    email,
                    username,
                    password_hash,
                    digest,
                    stamp,
                    stamp + CODE_LIFETIME,
                    stamp - CODE_COOLDOWN,
                ),
            )

            if result.rowcount != 1:
                return error(
                    "Подожди перед повторной отправкой",
                    429,
                )

        sent = send_signup_code(
            email,
            username,
            code,
        )

        if not sent:
            with transaction() as connection:
                connection.execute(
                    """
                    DELETE FROM signups
                    WHERE email=?
                    AND code_hash=?
                    """,
                    (
                        email,
                        digest,
                    ),
                )

            return mail_unavailable()

        return jsonify(
            ok=True,
            ticket=ticket,
            expires_in=CODE_LIFETIME,
            resend_after=CODE_COOLDOWN,
            message="Код отправлен на почту",
        )

    # =========================================
    # Регистрация — проверка кода
    # =========================================

    @api.post("/api/signup/verify")
    def signup_verify():
        if len(MAIL_SECRET) < 32:
            return mail_unavailable()

        if not rate_ok(
            f"signup-verify:{client_ip()}",
            30,
            600,
        ):
            return too_many()

        data = payload()

        email = normalize_email(
            data.get("email")
        )

        code = data.get("code")
        ticket = data.get("ticket")

        if not valid_email(email):
            return error(
                "Некорректная почта"
            )

        if not valid_code(code):
            return error(
                "Введи шестизначный код"
            )

        if not valid_token(ticket):
            return error(
                "Начни регистрацию заново"
            )

        digest = code_digest(
            "signup",
            f"{email}:{ticket}",
            code,
        )

        try:
            with transaction() as connection:
                result = connection.execute(
                    """
                    UPDATE signups
                    SET attempts=attempts+1
                    WHERE email=?
                    AND expires_at>?
                    AND attempts<?
                    """,
                    (
                        email,
                        now(),
                        MAX_ATTEMPTS,
                    ),
                )

                if result.rowcount != 1:
                    return error(
                        "Код истёк или попытки закончились. "
                        "Запроси новый код."
                    )

                signup = one(
                    """
                    SELECT
                        username,
                        password_hash,
                        code_hash,
                        attempts
                    FROM signups
                    WHERE email=?
                    """,
                    (email,),
                )

                if not signup:
                    return error(
                        "Регистрация не найдена"
                    )

                if not hmac.compare_digest(
                    signup["code_hash"],
                    digest,
                ):
                    return jsonify(
                        error="Неверный код",
                        attempts_left=max(
                            0,
                            MAX_ATTEMPTS
                            - signup["attempts"],
                        ),
                    ), 400

                username = signup["username"]

                if username_exists(username):
                    return error(
                        "Имя пользователя уже занято",
                        409,
                    )

                if email_owner(email):
                    return error(
                        "Почта уже используется",
                        409,
                    )

                stamp = utc_now()

                user_id = insert_id(
                    """
                    INSERT INTO users(
                        username,
                        display_name,
                        password_hash,
                        email,
                        email_verified_at,
                        last_seen
                    )
                    VALUES(?,?,?,?,?,?)
                    """,
                    (
                        username,
                        username,
                        signup["password_hash"],
                        email,
                        stamp,
                        stamp,
                    ),
                )

                connection.execute(
                    """
                    DELETE FROM signups
                    WHERE email=?
                    """,
                    (email,),
                )

                token = create_session(user_id)

        except DB_ERRORS:
            return error(
                "Имя пользователя или почта уже заняты",
                409,
            )

        return jsonify(
            ok=True,
            token=token,
            user={
                "id": user_id,
                "username": username,
                "display_name": username,
            },
        ), 201

    # =========================================
    # Информация о привязанной почте
    # =========================================

    @api.get("/api/email")
    @auth_required
    def email_information():
        current = int(g.user["id"])

        row = one(
            """
            SELECT
                email,
                email_verified_at
            FROM users
            WHERE id=?
            """,
            (current,),
        )

        return jsonify(
            email=row["email"],
            verified=bool(
                row["email"]
                and row["email_verified_at"]
            ),
        )

    # =========================================
    # Привязка электронной почты
    # =========================================

    @api.post("/api/email/start")
    @auth_required
    def email_start():
        if not mail_ready():
            return mail_unavailable()

        current = int(g.user["id"])

        if not rate_ok(
            f"email-start:{current}",
            5,
            1800,
        ):
            return too_many()

        data = payload()

        email = normalize_email(
            data.get("email")
        )

        password = data.get("password")

        if not valid_email(email):
            return error(
                "Некорректная почта"
            )

        if (
            not isinstance(password, str)
            or not 1 <= len(password) <= 200
        ):
            return error(
                "Введи текущий пароль"
            )

        user = one(
            """
            SELECT
                email,
                email_verified_at,
                password_hash
            FROM users
            WHERE id=?
            """,
            (current,),
        )

        if not check_password_hash(
            user["password_hash"],
            password,
        ):
            return error(
                "Неверный пароль",
                403,
            )

        if (
            user["email"]
            and user["email_verified_at"]
        ):
            return error(
                "Почта уже подтверждена",
                409,
            )

        owner = email_owner(email)

        if owner and owner["id"] != current:
            return error(
                "Эта почта уже используется",
                409,
            )

        if not rate_ok(
            f"email-bind:{email}",
            5,
            1800,
        ):
            return too_many()

        stamp = now()
        code = make_code()

        digest = code_digest(
            "binding",
            f"{current}:{email}",
            code,
        )

        with transaction() as connection:
            result = connection.execute(
                """
                INSERT INTO email_codes(
                    user_id,
                    email,
                    code_hash,
                    attempts,
                    sent_at,
                    expires_at
                )
                VALUES(?,?,?,0,?,?)
                ON CONFLICT(user_id)
                DO UPDATE SET
                    email=excluded.email,
                    code_hash=excluded.code_hash,
                    attempts=0,
                    sent_at=excluded.sent_at,
                    expires_at=excluded.expires_at
                WHERE email_codes.sent_at<=?
                """,
                (
                    current,
                    email,
                    digest,
                    stamp,
                    stamp + CODE_LIFETIME,
                    stamp - CODE_COOLDOWN,
                ),
            )

            if result.rowcount != 1:
                return error(
                    "Подожди перед повторной отправкой",
                    429,
                )

        if not send_binding_code(
            email,
            code,
        ):
            with transaction() as connection:
                connection.execute(
                    """
                    DELETE FROM email_codes
                    WHERE user_id=?
                    AND code_hash=?
                    """,
                    (
                        current,
                        digest,
                    ),
                )

            return mail_unavailable()

        return jsonify(
            ok=True,
            expires_in=CODE_LIFETIME,
            resend_after=CODE_COOLDOWN,
        )

    # =========================================
    # Подтверждение привязанной почты
    # =========================================

    @api.post("/api/email/verify")
    @auth_required
    def email_verify():
        if len(MAIL_SECRET) < 32:
            return mail_unavailable()

        current = int(g.user["id"])

        if not rate_ok(
            f"email-verify:{current}",
            15,
            600,
        ):
            return too_many()

        code = payload().get("code")

        if not valid_code(code):
            return error(
                "Введи шестизначный код"
            )

        try:
            with transaction() as connection:
                result = connection.execute(
                    """
                    UPDATE email_codes
                    SET attempts=attempts+1
                    WHERE user_id=?
                    AND attempts<?
                    AND expires_at>?
                    """,
                    (
                        current,
                        MAX_ATTEMPTS,
                        now(),
                    ),
                )

                if result.rowcount != 1:
                    return error(
                        "Код истёк или попытки закончились"
                    )

                row = one(
                    """
                    SELECT
                        email,
                        code_hash,
                        attempts
                    FROM email_codes
                    WHERE user_id=?
                    """,
                    (current,),
                )

                email = row["email"]

                digest = code_digest(
                    "binding",
                    f"{current}:{email}",
                    code,
                )

                if not hmac.compare_digest(
                    row["code_hash"],
                    digest,
                ):
                    return jsonify(
                        error="Неверный код",
                        attempts_left=max(
                            0,
                            MAX_ATTEMPTS
                            - row["attempts"],
                        ),
                    ), 400

                owner = email_owner(email)

                if owner and owner["id"] != current:
                    return error(
                        "Эта почта уже используется",
                        409,
                    )

                updated = connection.execute(
                    """
                    UPDATE users
                    SET email=?,
                        email_verified_at=?
                    WHERE id=?
                    AND email_verified_at IS NULL
                    """,
                    (
                        email,
                        utc_now(),
                        current,
                    ),
                )

                if updated.rowcount != 1:
                    return error(
                        "Почта уже подтверждена",
                        409,
                    )

                connection.execute(
                    """
                    DELETE FROM email_codes
                    WHERE user_id=?
                    """,
                    (current,),
                )

        except DB_ERRORS:
            return error(
                "Эта почта уже используется",
                409,
            )

        return jsonify(
            ok=True,
            email=email,
            verified=True,
        )

    # =========================================
    # Восстановление пароля
    # =========================================

    @api.post("/api/password/forgot")
    def password_forgot():
        if not (
            mail_ready()
            and public_url_ready()
        ):
            return mail_unavailable()

        if not rate_ok(
            f"forgot-ip:{client_ip()}",
            10,
            900,
        ):
            return too_many()

        email = normalize_email(
            payload().get("email")
        )

        if not valid_email(email):
            return error(
                "Введи корректную почту"
            )

        def accepted():
            return jsonify(
                ok=True,
                message=(
                    "Если аккаунт с подтверждённой "
                    "почтой существует, на неё будет "
                    "отправлена ссылка восстановления."
                ),
            )

        if not rate_ok(
            f"forgot-email:{email}",
            4,
            1800,
        ):
            return accepted()

        user = one(
            """
            SELECT id
            FROM users
            WHERE email=?
            AND email_verified_at IS NOT NULL
            """,
            (email,),
        )

        if not user:
            return accepted()

        user_id = user["id"]

        token = secrets.token_urlsafe(32)

        digest = reset_digest(token)

        stamp = now()

        with transaction() as connection:
            # Сериализация запросов восстановления
            # для одного пользователя.

            locked = connection.execute(
                """
                UPDATE users
                SET email=email
                WHERE id=?
                AND email=?
                AND email_verified_at IS NOT NULL
                """,
                (
                    user_id,
                    email,
                ),
            )

            if locked.rowcount != 1:
                return accepted()

            previous = one(
                """
                SELECT created_at
                FROM password_resets
                WHERE user_id=?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (user_id,),
            )

            if (
                previous
                and stamp - previous["created_at"]
                < RESET_COOLDOWN
            ):
                return accepted()

            connection.execute(
                """
                UPDATE password_resets
                SET used_at=?
                WHERE user_id=?
                AND used_at IS NULL
                """,
                (
                    stamp,
                    user_id,
                ),
            )

            connection.execute(
                """
                INSERT INTO password_resets(
                    user_id,
                    token_hash,
                    created_at,
                    expires_at
                )
                VALUES(?,?,?,?)
                """,
                (
                    user_id,
                    digest,
                    stamp,
                    stamp + RESET_LIFETIME,
                ),
            )

        sent = send_reset_link(
            email,
            token,
        )

        if not sent:
            with transaction() as connection:
                connection.execute(
                    """
                    DELETE FROM password_resets
                    WHERE token_hash=?
                    """,
                    (digest,),
                )

        return accepted()

    # =========================================
    # Установка нового пароля
    # =========================================

    @api.post("/api/password/reset")
    def password_reset():
        if not rate_ok(
            f"reset-ip:{client_ip()}",
            15,
            600,
        ):
            return too_many()

        data = payload()

        token = data.get("token")
        password = data.get("password")

        if not valid_token(token):
            return error(
                "Некорректная ссылка восстановления"
            )

        if not valid_password(password):
            return error(
                "Пароль должен содержать "
                "от 8 до 200 символов"
            )

        digest = reset_digest(token)

        reset = one(
            """
            SELECT user_id
            FROM password_resets
            WHERE token_hash=?
            AND used_at IS NULL
            AND expires_at>?
            """,
            (
                digest,
                now(),
            ),
        )

        if not reset:
            return error(
                "Ссылка недействительна "
                "или срок её действия истёк"
            )

        user_id = reset["user_id"]

        password_hash = make_password(
            password
        )

        with transaction() as connection:
            locked = connection.execute(
                """
                UPDATE users
                SET email=email
                WHERE id=?
                """,
                (user_id,),
            )

            if locked.rowcount != 1:
                return error(
                    "Ссылка недействительна"
                )

            stamp = now()

            claimed = connection.execute(
                """
                UPDATE password_resets
                SET used_at=?
                WHERE token_hash=?
                AND user_id=?
                AND used_at IS NULL
                AND expires_at>?
                """,
                (
                    stamp,
                    digest,
                    user_id,
                    stamp,
                ),
            )

            if claimed.rowcount != 1:
                return error(
                    "Ссылка недействительна "
                    "или уже использована"
                )

            connection.execute(
                """
                UPDATE users
                SET password_hash=?,
                    token=NULL
                WHERE id=?
                """,
                (
                    password_hash,
                    user_id,
                ),
            )

            # Завершение существующих сеансов.

            connection.execute(
                """
                DELETE FROM sessions
                WHERE user_id=?
                """,
                (user_id,),
            )

            # Отмена остальных ссылок.

            connection.execute(
                """
                UPDATE password_resets
                SET used_at=?
                WHERE user_id=?
                AND used_at IS NULL
                """,
                (
                    stamp,
                    user_id,
                ),
            )

            # Сброс незавершённых подтверждений.

            connection.execute(
                """
                DELETE FROM email_codes
                WHERE user_id=?
                """,
                (user_id,),
            )

        return jsonify(
            ok=True,
            message=(
                "Пароль изменён. "
                "Войди в аккаунт заново."
            ),
        )

    # =========================================
    # Регистрация модуля
    # =========================================

    app.register_blueprint(api)

    if not mail_ready():
        app.logger.warning(
            "ZERO Aurora: SMTP is not configured"
        )

    if not public_url_ready():
        app.logger.warning(
            "ZERO Aurora: ZERO_PUBLIC_URL "
            "is not configured"
        )

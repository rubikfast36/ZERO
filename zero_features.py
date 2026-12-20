"""
ZERO v0.20 — Aurora
Extended chat features.

SQLite + PostgreSQL.
"""

import time

from flask import (
    Blueprint,
    g,
    jsonify,
    request,
)

from zero_database import (
    db,
    one,
    many,
    transaction,
    utc_now,
)


# =============================================
# Константы
# =============================================

MAX_ID = 2147483647
MAX_BIGINT = 9223372036854775807

MAX_DRAFT_LENGTH = 2000
MAX_ALIAS_LENGTH = 40

ALLOWED_REACTIONS = frozenset({
    "❤️", "👍", "👎", "😂",
    "🔥", "😍", "😢", "😮",
    "👏", "🤔", "😁", "🤯",
    "😱", "🤬", "🎉", "🥰",
    "🤩", "🤝", "🙏", "💯",
    "💜", "💙", "💚", "🖤",
    "💔", "😎", "🤗", "🥺",
    "👀", "⚡", "✨", "🤣",
    "🫡", "🫶", "😈", "🤡",
    "😭", "😘", "😅", "👌",
})


# =============================================
# Общие функции
# =============================================

def now_ms():
    return int(time.time() * 1000)


def uid():
    return int(g.user["id"])


def error(text, status=400):
    return jsonify(error=text), status


def too_many():
    return error(
        "Слишком много запросов. Подожди немного.",
        429,
    )


def payload():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return {}

    return data


def safe_int(value, default=0):
    try:
        return int(value)
    except (
        TypeError,
        ValueError,
        OverflowError,
    ):
        return default


def valid_id(value):
    return (
        type(value) is int
        and 1 <= value <= MAX_ID
    )


def page_limit(default=50, maximum=100):
    limit = safe_int(
        request.args.get("limit"),
        default,
    )

    return max(
        1,
        min(maximum, limit),
    )


def user_exists(user_id):
    if not valid_id(user_id):
        return False

    return bool(
        one(
            """
            SELECT id
            FROM users
            WHERE id=?
            """,
            (user_id,),
        )
    )


# =============================================
# Блокировки
# =============================================

def blocked(first, second):
    """
    Проверяет блокировку в обоих направлениях.
    """

    if first == second:
        return False

    if not (
        valid_id(first)
        and valid_id(second)
    ):
        return True

    row = one(
        """
        SELECT 1
        FROM user_blocks
        WHERE (
            blocker_id=?
            AND blocked_id=?
        )
        OR (
            blocker_id=?
            AND blocked_id=?
        )
        LIMIT 1
        """,
        (
            first,
            second,
            second,
            first,
        ),
    )

    return bool(row)


def check_peer(current, peer):
    if not valid_id(peer):
        return error(
            "Некорректный собеседник"
        )

    if not user_exists(peer):
        return error(
            "Пользователь не найден",
            404,
        )

    if blocked(current, peer):
        return error(
            "Переписка недоступна",
            403,
        )

    return None


# =============================================
# События синхронизации
# =============================================

def event(
    user_id,
    peer_id,
    message_id,
    event_type,
):
    """
    Добавляет событие в текущую транзакцию.

    Не выполняет commit самостоятельно.
    """

    db().execute(
        """
        INSERT INTO chat_events(
            user_id,
            peer_id,
            message_id,
            event_type
        )
        VALUES(?,?,?,?)
        """,
        (
            user_id,
            peer_id,
            message_id,
            event_type,
        ),
    )


def conversation_event(
    first,
    second,
    message_id,
    event_type,
):
    """
    Синхронизация между участниками диалога.
    """

    event(
        first,
        second,
        message_id,
        event_type,
    )

    if first != second:
        event(
            second,
            first,
            message_id,
            event_type,
        )


# =============================================
# Получение доступного сообщения
# =============================================

def available_message(mid, current):
    if not valid_id(mid):
        return None

    row = one(
        """
        SELECT
            m.id,
            m.sender_id,
            m.receiver_id,
            m.body,
            m.created_at,
            m.edited_at,
            m.reply_to,
            m.forwarded_from
        FROM messages m
        WHERE m.id=?
        AND (
            m.sender_id=?
            OR m.receiver_id=?
        )
        AND NOT EXISTS(
            SELECT 1
            FROM hidden_messages h
            WHERE h.user_id=?
            AND h.message_id=m.id
        )
        """,
        (
            mid,
            current,
            current,
            current,
        ),
    )

    if not row:
        return None

    peer = (
        row["receiver_id"]
        if row["sender_id"] == current
        else row["sender_id"]
    )

    if blocked(current, peer):
        return None

    row["peer_id"] = peer

    return row


# =============================================
# Дополнение сообщений
# =============================================

def add_message_features(rows, current):
    """
    Добавляет к доступным сообщениям:
    - вложения;
    - реакции;
    - признак избранного;
    - сведения об авторе пересылки.

    Доступ к самим сообщениям должен быть
    проверен вызывающим маршрутом.
    """

    if not rows:
        return []

    ids = list({
        row["id"]
        for row in rows
    })

    attachments = {}
    reactions = {}
    favorites = set()

    # Разбиваем запросы на части для
    # совместимости с ограничениями SQLite.

    for start in range(0, len(ids), 400):
        batch = ids[start:start + 400]

        marks = ",".join(
            "?" for _ in batch
        )

        files = many(
            f"""
            SELECT
                id,
                message_id,
                filename,
                mime,
                size,
                kind,
                duration,
                width,
                height
            FROM attachments
            WHERE message_id IN ({marks})
            ORDER BY id ASC
            """,
            batch,
        )

        for item in files:
            filename = (
                item.get("filename")
                or ""
            )

            item["is_circle"] = (
                item["kind"] == "video"
                and filename.lower().startswith(
                    "circle-"
                )
            )

            item["is_voice"] = (
                item["kind"] == "audio"
                and filename.lower().startswith(
                    "voice-"
                )
            )

            attachments.setdefault(
                item["message_id"],
                [],
            ).append(item)

        reaction_rows = many(
            f"""
            SELECT
                message_id,
                emoji,
                COUNT(*) AS reaction_count,
                MAX(
                    CASE
                        WHEN user_id=?
                        THEN 1
                        ELSE 0
                    END
                ) AS mine
            FROM message_reactions
            WHERE message_id IN ({marks})
            GROUP BY message_id,emoji
            ORDER BY reaction_count DESC,
                     emoji ASC
            """,
            [
                current,
                *batch,
            ],
        )

        for item in reaction_rows:
            reactions.setdefault(
                item["message_id"],
                [],
            ).append({
                "emoji": item["emoji"],
                "count": int(
                    item["reaction_count"]
                ),
                "mine": bool(item["mine"]),
            })

        favorite_rows = many(
            f"""
            SELECT message_id
            FROM message_favorites
            WHERE user_id=?
            AND message_id IN ({marks})
            """,
            [
                current,
                *batch,
            ],
        )

        favorites.update(
            item["message_id"]
            for item in favorite_rows
        )

    for row in rows:
        mid = row["id"]

        files = attachments.get(
            mid,
            [],
        )

        row["attachment"] = (
            files[0]
            if files else None
        )

        row["attachments"] = files

        row["reactions"] = reactions.get(
            mid,
            [],
        )

        row["favorite"] = mid in favorites

        row["is_forwarded"] = bool(
            row.get("forwarded_from")
        )

    return rows


# =============================================
# Регистрация маршрутов
# =============================================

def register_features(
    app,
    auth_required,
    rate_ok,
):
    api = Blueprint(
        "zero_features",
        __name__,
    )

    # =========================================
    # Реакции
    # =========================================

    @api.route(
        "/api/messages/<int:mid>/reaction",
        methods=["PUT", "DELETE"],
    )
    @auth_required
    def message_reaction(mid):
        current = uid()

        if not rate_ok(
            f"reaction:{current}",
            60,
            60,
        ):
            return too_many()

        message = available_message(
            mid,
            current,
        )

        if not message:
            return error(
                "Сообщение недоступно",
                404,
            )

        peer = message["peer_id"]

        emoji = None

        if request.method == "PUT":
            emoji = payload().get("emoji")

            if (
                not isinstance(emoji, str)
                or emoji not in ALLOWED_REACTIONS
            ):
                return error(
                    "Недоступная реакция"
                )

        with transaction() as connection:
            if request.method == "DELETE":
                connection.execute(
                    """
                    DELETE FROM message_reactions
                    WHERE message_id=?
                    AND user_id=?
                    """,
                    (
                        mid,
                        current,
                    ),
                )

            else:
                connection.execute(
                    """
                    INSERT INTO message_reactions(
                        message_id,
                        user_id,
                        emoji,
                        created_at
                    )
                    VALUES(?,?,?,?)
                    ON CONFLICT(
                        message_id,
                        user_id
                    )
                    DO UPDATE SET
                        emoji=excluded.emoji,
                        created_at=excluded.created_at
                    """,
                    (
                        mid,
                        current,
                        emoji,
                        utc_now(),
                    ),
                )

            conversation_event(
                current,
                peer,
                mid,
                "reaction",
            )

        result = add_message_features(
            [{"id": mid}],
            current,
        )[0]

        return jsonify(
            ok=True,
            message_id=mid,
            reactions=result["reactions"],
        )

    # =========================================
    # Добавление и удаление из избранного
    # =========================================

    @api.route(
        "/api/messages/<int:mid>/favorite",
        methods=["PUT", "DELETE"],
    )
    @auth_required
    def favorite_message(mid):
        current = uid()

        if not rate_ok(
            f"favorite:{current}",
            90,
            60,
        ):
            return too_many()

        message = available_message(
            mid,
            current,
        )

        if not message:
            return error(
                "Сообщение недоступно",
                404,
            )

        favorite = request.method == "PUT"

        with transaction() as connection:
            if favorite:
                connection.execute(
                    """
                    INSERT INTO message_favorites(
                        user_id,
                        message_id
                    )
                    VALUES(?,?)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        current,
                        mid,
                    ),
                )

            else:
                connection.execute(
                    """
                    DELETE FROM message_favorites
                    WHERE user_id=?
                    AND message_id=?
                    """,
                    (
                        current,
                        mid,
                    ),
                )

            # Избранное — личная настройка.

            event(
                current,
                message["peer_id"],
                mid,
                "favorite",
            )

        return jsonify(
            ok=True,
            message_id=mid,
            favorite=favorite,
        )

    # =========================================
    # Получение избранных сообщений
    # =========================================

    @api.get("/api/favorites")
    @auth_required
    def get_favorites():
        current = uid()

        limit = page_limit()

        before = safe_int(
            request.args.get("before"),
            MAX_BIGINT,
        )

        if not 1 <= before <= MAX_BIGINT:
            return error(
                "Некорректный курсор"
            )

        rows = many(
            """
            SELECT
                m.id,
                m.sender_id,
                m.receiver_id,
                m.body,
                m.created_at,
                m.edited_at,
                m.reply_to,
                m.forwarded_from,
                f.created_at AS favorite_at,
                u.id AS peer_id,
                u.username AS peer_username,
                u.display_name AS peer_name
            FROM message_favorites f
            JOIN messages m
                ON m.id=f.message_id
            JOIN users u
                ON u.id=(
                    CASE
                        WHEN m.sender_id=?
                        THEN m.receiver_id
                        ELSE m.sender_id
                    END
                )
            WHERE f.user_id=?
            AND m.id<?
            AND (
                m.sender_id=?
                OR m.receiver_id=?
            )
            AND NOT EXISTS(
                SELECT 1
                FROM hidden_messages h
                WHERE h.user_id=?
                AND h.message_id=m.id
            )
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
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (
                current,
                current,
                before,
                current,
                current,
                current,
                current,
                current,
                limit + 1,
            ),
        )

        has_more = len(rows) > limit

        rows = rows[:limit]

        rows = add_message_features(
            rows,
            current,
        )

        return jsonify(
            messages=rows,
            has_more=has_more,
            next_before=(
                rows[-1]["id"]
                if rows else None
            ),
        )

    # =========================================
    # Удаление сообщения только у себя
    # =========================================

    @api.post("/api/messages/<int:mid>/hide")
    @auth_required
    def hide_message(mid):
        current = uid()

        if not rate_ok(
            f"hide:{current}",
            100,
            60,
        ):
            return too_many()

        message = available_message(
            mid,
            current,
        )

        if not message:
            return error(
                "Сообщение недоступно",
                404,
            )

        with transaction() as connection:
            connection.execute(
                """
                INSERT INTO hidden_messages(
                    user_id,
                    message_id
                )
                VALUES(?,?)
                ON CONFLICT DO NOTHING
                """,
                (
                    current,
                    mid,
                ),
            )

            connection.execute(
                """
                DELETE FROM message_favorites
                WHERE user_id=?
                AND message_id=?
                """,
                (
                    current,
                    mid,
                ),
            )

            connection.execute(
                """
                DELETE FROM chat_pins
                WHERE user_id=?
                AND message_id=?
                """,
                (
                    current,
                    mid,
                ),
            )

            # Событие получает только пользователь,
            # который скрыл сообщение.

            event(
                current,
                message["peer_id"],
                mid,
                "hide",
            )

        return jsonify(
            ok=True,
            message_id=mid,
            hidden=True,
        )

    # =========================================
    # Индивидуальные настройки диалога
    # =========================================

    @api.route(
        "/api/chats/<int:peer>/settings",
        methods=["GET", "PATCH"],
    )
    @auth_required
    def chat_settings(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        def read_settings():
            row = one(
                """
                SELECT
                    pinned,
                    pinned_at,
                    archived,
                    muted,
                    alias
                FROM chat_settings
                WHERE user_id=?
                AND peer_id=?
                """,
                (
                    current,
                    peer,
                ),
            )

            if not row:
                return {
                    "pinned": False,
                    "pinned_at": 0,
                    "archived": False,
                    "muted": False,
                    "alias": "",
                }

            return {
                "pinned": bool(row["pinned"]),
                "pinned_at": row["pinned_at"],
                "archived": bool(row["archived"]),
                "muted": bool(row["muted"]),
                "alias": row["alias"],
            }

        if request.method == "GET":
            return jsonify(
                settings=read_settings()
            )

        if not rate_ok(
            f"chat-settings:{current}",
            60,
            60,
        ):
            return too_many()

        data = payload()

        allowed = {
            "pinned",
            "archived",
            "muted",
            "alias",
        }

        if not data or set(data) - allowed:
            return error(
                "Некорректные настройки диалога"
            )

        updates = []
        params = []

        for key in (
            "pinned",
            "archived",
            "muted",
        ):
            if key not in data:
                continue

            if type(data[key]) is not bool:
                return error(
                    "Некорректное значение настройки"
                )

            updates.append(
                f"{key}=?"
            )

            params.append(
                int(data[key])
            )

        if "pinned" in data:
            updates.append("pinned_at=?")

            params.append(
                now_ms()
                if data["pinned"]
                else 0
            )

        if "alias" in data:
            alias = data["alias"]

            if not isinstance(alias, str):
                return error(
                    "Некорректное имя"
                )

            alias = " ".join(
                alias.split()
            )

            if len(alias) > MAX_ALIAS_LENGTH:
                return error(
                    "Имя — до 40 символов"
                )

            updates.append("alias=?")
            params.append(alias)

        with transaction() as connection:
            connection.execute(
                """
                INSERT INTO chat_settings(
                    user_id,
                    peer_id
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
                f"""
                UPDATE chat_settings
                SET {", ".join(updates)}
                WHERE user_id=?
                AND peer_id=?
                """,
                [
                    *params,
                    current,
                    peer,
                ],
            )

            event(
                current,
                peer,
                None,
                "settings",
            )

            result = read_settings()

        return jsonify(
            ok=True,
            settings=result,
        )
    # =========================================
    # Закреплённые сообщения
    # =========================================

    @api.route(
        "/api/chats/<int:peer>/pin",
        methods=["GET", "PUT", "DELETE"],
    )
    @auth_required
    def pinned_message(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        if request.method == "GET":
            message = one(
                """
                SELECT
                    m.id,
                    m.sender_id,
                    m.receiver_id,
                    m.body,
                    m.created_at,
                    m.edited_at,
                    m.reply_to,
                    m.forwarded_from,
                    p.created_at AS pinned_at
                FROM chat_pins p
                JOIN messages m
                    ON m.id=p.message_id
                WHERE p.user_id=?
                AND p.peer_id=?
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
                """,
                (
                    current,
                    peer,
                    current,
                    peer,
                    peer,
                    current,
                    current,
                ),
            )

            if message:
                message = add_message_features(
                    [message],
                    current,
                )[0]

            return jsonify(
                message=message,
            )

        if not rate_ok(
            f"pin:{current}",
            40,
            60,
        ):
            return too_many()

        if request.method == "DELETE":
            with transaction() as connection:
                connection.execute(
                    """
                    DELETE FROM chat_pins
                    WHERE user_id=?
                    AND peer_id=?
                    """,
                    (
                        current,
                        peer,
                    ),
                )

                event(
                    current,
                    peer,
                    None,
                    "unpin",
                )

            return jsonify(
                ok=True,
                pinned=False,
            )

        mid = payload().get(
            "message_id"
        )

        if not valid_id(mid):
            return error(
                "Некорректный номер сообщения"
            )

        message = available_message(
            mid,
            current,
        )

        if (
            not message
            or message["peer_id"] != peer
        ):
            return error(
                "Сообщение недоступно",
                404,
            )

        with transaction() as connection:
            connection.execute(
                """
                INSERT INTO chat_pins(
                    user_id,
                    peer_id,
                    message_id,
                    created_at
                )
                VALUES(?,?,?,?)
                ON CONFLICT(
                    user_id,
                    peer_id
                )
                DO UPDATE SET
                    message_id=excluded.message_id,
                    created_at=excluded.created_at
                """,
                (
                    current,
                    peer,
                    mid,
                    utc_now(),
                ),
            )

            event(
                current,
                peer,
                mid,
                "pin",
            )

        return jsonify(
            ok=True,
            pinned=True,
            message_id=mid,
        )

    # =========================================
    # Черновики сообщений
    # =========================================

    @api.route(
        "/api/chats/<int:peer>/draft",
        methods=["GET", "PUT", "DELETE"],
    )
    @auth_required
    def chat_draft(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        def read_draft():
            row = one(
                """
                SELECT
                    body,
                    updated_at,
                    revision
                FROM chat_drafts
                WHERE user_id=?
                AND peer_id=?
                """,
                (
                    current,
                    peer,
                ),
            )

            if row:
                return row

            return {
                "body": "",
                "updated_at": 0,
                "revision": 0,
            }

        if request.method == "GET":
            return jsonify(
                draft=read_draft()
            )

        if not rate_ok(
            f"draft:{current}",
            120,
            60,
        ):
            return too_many()

        data = payload()

        if request.method == "DELETE":
            body = ""
        else:
            body = data.get("body")

        if not isinstance(body, str):
            return error(
                "Некорректный черновик"
            )

        if len(body) > MAX_DRAFT_LENGTH:
            return error(
                "Черновик — до 2000 символов"
            )

        revision = data.get(
            "revision"
        )

        if (
            type(revision) is not int
            or revision < 0
            or revision >= 2**62
        ):
            return error(
                "Необходимо указать версию черновика"
            )

        stamp = now_ms()

        with transaction() as connection:
            if revision == 0:
                connection.execute(
                    """
                    INSERT INTO chat_drafts(
                        user_id,
                        peer_id,
                        body,
                        updated_at,
                        revision
                    )
                    VALUES(?,?,?,0,0)
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        current,
                        peer,
                        "",
                    ),
                )

            result = connection.execute(
                """
                UPDATE chat_drafts
                SET
                    body=?,
                    updated_at=?,
                    revision=revision+1
                WHERE user_id=?
                AND peer_id=?
                AND revision=?
                """,
                (
                    body,
                    stamp,
                    current,
                    peer,
                    revision,
                ),
            )

            if result.rowcount != 1:
                return jsonify(
                    error=(
                        "Черновик изменён "
                        "на другом устройстве"
                    ),
                    draft=read_draft(),
                ), 409

            event(
                current,
                peer,
                None,
                "draft",
            )

            result_draft = read_draft()

        return jsonify(
            ok=True,
            draft=result_draft,
        )

    # =========================================
    # Индикатор набора текста
    # =========================================

    @api.route(
        "/api/chats/<int:peer>/typing",
        methods=["GET", "POST", "DELETE"],
    )
    @auth_required
    def chat_typing(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        if current == peer:
            return jsonify(
                ok=True,
                typing=False,
                expires_at=0,
            )

        stamp = now_ms()

        if request.method == "GET":
            row = one(
                """
                SELECT
                    t.expires_at,
                    u.privacy_typing
                FROM chat_typing t
                JOIN users u
                    ON u.id=t.sender_id
                WHERE t.sender_id=?
                AND t.receiver_id=?
                AND t.expires_at>?
                """,
                (
                    peer,
                    current,
                    stamp,
                ),
            )

            visible = bool(
                row
                and row["privacy_typing"]
            )

            return jsonify(
                typing=visible,
                expires_at=(
                    row["expires_at"]
                    if visible else 0
                ),
            )

        if not rate_ok(
            f"typing:{current}",
            100,
            60,
        ):
            return too_many()

        if request.method == "DELETE":
            active = False

        else:
            data = payload()

            active = data.get(
                "typing",
                True,
            )

            if type(active) is not bool:
                return error(
                    "Некорректный статус набора"
                )

        if not g.user["privacy_typing"]:
            active = False

        expires_at = (
            stamp + 5500
            if active else 0
        )

        with transaction() as connection:
            if active:
                connection.execute(
                    """
                    INSERT INTO chat_typing(
                        sender_id,
                        receiver_id,
                        expires_at
                    )
                    VALUES(?,?,?)
                    ON CONFLICT(
                        sender_id,
                        receiver_id
                    )
                    DO UPDATE SET
                        expires_at=excluded.expires_at
                    """,
                    (
                        current,
                        peer,
                        expires_at,
                    ),
                )

            else:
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

        return jsonify(
            ok=True,
            typing=active,
            expires_at=expires_at,
        )

    # =========================================
    # Галерея медиафайлов
    # =========================================

    @api.get("/api/chats/<int:peer>/gallery")
    @auth_required
    def media_gallery(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        category = request.args.get(
            "kind",
            "all",
        ).strip().lower()

        allowed = {
            "all",
            "media",
            "image",
            "video",
            "audio",
            "voice",
            "circle",
            "file",
        }

        if category not in allowed:
            return error(
                "Неизвестная категория медиа"
            )

        limit = page_limit(
            default=60,
            maximum=100,
        )

        before = safe_int(
            request.args.get("before"),
            MAX_BIGINT,
        )

        if not 1 <= before <= MAX_BIGINT:
            return error(
                "Некорректный курсор"
            )

        sql = """
            SELECT
                a.id,
                a.message_id,
                a.filename,
                a.mime,
                a.size,
                a.kind,
                a.duration,
                a.width,
                a.height,
                a.created_at,
                m.sender_id,
                m.receiver_id,
                m.body AS caption
            FROM attachments a
            JOIN messages m
                ON m.id=a.message_id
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
            AND a.id<?
            AND NOT EXISTS(
                SELECT 1
                FROM hidden_messages h
                WHERE h.user_id=?
                AND h.message_id=m.id
            )
        """

        params = [
            current,
            peer,
            peer,
            current,
            before,
            current,
        ]

        if category == "image":
            sql += """
                AND a.kind='image'
            """

        elif category == "video":
            sql += """
                AND a.kind='video'
                AND LOWER(a.filename)
                    NOT LIKE ?
            """

            params.append("circle-%")

        elif category == "audio":
            sql += """
                AND a.kind='audio'
                AND LOWER(a.filename)
                    NOT LIKE ?
            """

            params.append("voice-%")

        elif category == "voice":
            sql += """
                AND a.kind='audio'
                AND LOWER(a.filename)
                    LIKE ?
            """

            params.append("voice-%")

        elif category == "circle":
            sql += """
                AND a.kind='video'
                AND LOWER(a.filename)
                    LIKE ?
            """

            params.append("circle-%")

        elif category == "file":
            sql += """
                AND a.kind='file'
            """

        elif category == "media":
            sql += """
                AND a.kind IN(
                    'image',
                    'video'
                )
            """

        sql += """
            ORDER BY a.id DESC
            LIMIT ?
        """

        params.append(limit + 1)

        rows = many(
            sql,
            params,
        )

        has_more = len(rows) > limit

        rows = rows[:limit]

        for item in rows:
            filename = (
                item.get("filename")
                or ""
            ).lower()

            item["is_circle"] = (
                item["kind"] == "video"
                and filename.startswith(
                    "circle-"
                )
            )

            item["is_voice"] = (
                item["kind"] == "audio"
                and filename.startswith(
                    "voice-"
                )
            )

            item["url"] = (
                f"/api/media/{item['id']}"
            )

        return jsonify(
            items=rows,
            kind=category,
            has_more=has_more,
            next_before=(
                rows[-1]["id"]
                if rows else None
            ),
        )

    # =========================================
    # Поиск сообщений в переписке
    # =========================================

    @api.get("/api/chats/<int:peer>/search")
    @auth_required
    def search_messages(peer):
        current = uid()

        problem = check_peer(
            current,
            peer,
        )

        if problem:
            return problem

        if not rate_ok(
            f"search:{current}",
            60,
            60,
        ):
            return too_many()

        query = request.args.get(
            "q",
            "",
        ).strip()

        if not query:
            return jsonify(
                messages=[],
                has_more=False,
                next_before=None,
            )

        if len(query) > 150:
            return error(
                "Поисковый запрос слишком длинный"
            )

        before = safe_int(
            request.args.get("before"),
            MAX_BIGINT,
        )

        if not 1 <= before <= MAX_BIGINT:
            return error(
                "Некорректный курсор"
            )

        limit = page_limit(
            default=30,
            maximum=100,
        )

        pattern = (
            query.replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
        )

        rows = many(
            """
            SELECT
                m.id,
                m.sender_id,
                m.receiver_id,
                m.body,
                m.created_at,
                m.edited_at,
                m.reply_to,
                m.forwarded_from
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
            AND m.id<?
            AND LOWER(m.body)
                LIKE LOWER(?) ESCAPE '!'
            AND NOT EXISTS(
                SELECT 1
                FROM hidden_messages h
                WHERE h.user_id=?
                AND h.message_id=m.id
            )
            ORDER BY m.id DESC
            LIMIT ?
            """,
            (
                current,
                peer,
                peer,
                current,
                before,
                f"%{pattern}%",
                current,
                limit + 1,
            ),
        )

        has_more = len(rows) > limit

        rows = rows[:limit]

        rows = add_message_features(
            rows,
            current,
        )

        return jsonify(
            query=query,
            messages=rows,
            has_more=has_more,
            next_before=(
                rows[-1]["id"]
                if rows else None
            ),
        )

    # =========================================
    # Получение одного сообщения
    # =========================================

    @api.get("/api/messages/item/<int:mid>")
    @auth_required
    def single_message(mid):
        current = uid()

        message = available_message(
            mid,
            current,
        )

        if not message:
            return error(
                "Сообщение недоступно",
                404,
            )

        message = add_message_features(
            [message],
            current,
        )[0]

        return jsonify(
            message=message,
        )

    # =========================================
    # Настройки конфиденциальности
    # =========================================

    @api.route(
        "/api/privacy",
        methods=["GET", "PUT"],
    )
    @auth_required
    def privacy_settings():
        current = uid()

        fields = (
            "privacy_online",
            "privacy_typing",
            "privacy_receipts",
            "notification_preview",
        )

        def read_privacy():
            row = one(
                """
                SELECT
                    privacy_online,
                    privacy_typing,
                    privacy_receipts,
                    notification_preview
                FROM users
                WHERE id=?
                """,
                (current,),
            )

            return {
                key: bool(row[key])
                for key in fields
            }

        if request.method == "GET":
            return jsonify(
                privacy=read_privacy()
            )

        if not rate_ok(
            f"privacy:{current}",
            30,
            60,
        ):
            return too_many()

        data = payload()

        if not data:
            return error(
                "Нет настроек для сохранения"
            )

        unknown = set(data) - set(fields)

        if unknown:
            return error(
                "Неизвестная настройка"
            )

        updates = []
        params = []

        for key in fields:
            if key not in data:
                continue

            value = data[key]

            if type(value) is not bool:
                return error(
                    "Некорректное значение настройки"
                )

            updates.append(
                f"{key}=?"
            )

            params.append(value)

        updates.append(
            "profile_updated_at=?"
        )

        params.append(
            utc_now()
        )

        with transaction() as connection:
            connection.execute(
                f"""
                UPDATE users
                SET {", ".join(updates)}
                WHERE id=?
                """,
                [
                    *params,
                    current,
                ],
            )

            if data.get("privacy_typing") is False:
                connection.execute(
                    """
                    DELETE FROM chat_typing
                    WHERE sender_id=?
                    """,
                    (current,),
                )

            privacy = read_privacy()

        return jsonify(
            ok=True,
            privacy=privacy,
        )

    # =========================================
    # Список доступных реакций
    # =========================================

    @api.get("/api/reactions")
    @auth_required
    def available_reactions():
        return jsonify(
            reactions=sorted(
                ALLOWED_REACTIONS
            ),
        )

    # =========================================
    # Регистрация всех маршрутов модуля
    # =========================================

    app.register_blueprint(api)

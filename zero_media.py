"""
ZERO Aurora
Media storage and uploads.
"""

import os
import uuid
import mimetypes
import tempfile

from flask import (
    Blueprint,
    jsonify,
    request,
    send_file,
    g,
    current_app,
)

from zero_database import (
    db,
    one,
    transaction,
    insert_id,
    utc_now,
)

from zero_features import (
    blocked,
    conversation_event,
)


ROOT = os.path.dirname(
    os.path.abspath(__file__)
)

MAX_BYTES = 25 * 1024 * 1024

CHUNK_SIZE = 256 * 1024


def pick_upload_directory():

    custom = os.environ.get(
        "ZERO_UPLOAD_DIR",
        "",
    ).strip()

    if custom:

        path = os.path.abspath(custom)

        os.makedirs(
            path,
            exist_ok=True,
        )

        return path

    candidates = (
        "/data/uploads",
        "/app/data/uploads",
        "/mnt/data/zero_uploads",
    )

    for path in candidates:

        parent = os.path.dirname(path)

        if (
            os.path.isdir(parent)
            and os.access(parent, os.W_OK)
        ):

            os.makedirs(
                path,
                exist_ok=True,
            )

            return path

    path = os.path.join(
        ROOT,
        "uploads",
    )

    os.makedirs(
        path,
        exist_ok=True,
    )

    return path


UPLOAD_DIR = pick_upload_directory()


EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",

    "video/mp4": ".mp4",
    "video/webm": ".webm",

    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",

    "application/pdf": ".pdf",
    "application/zip": ".zip",

    "text/plain": ".txt",
    "text/csv": ".csv",
    "text/markdown": ".md",

    "application/json": ".json",

    (
        "application/vnd.openxmlformats-"
        "officedocument.wordprocessingml.document"
    ): ".docx",

    (
        "application/vnd.openxmlformats-"
        "officedocument.spreadsheetml.sheet"
    ): ".xlsx",
}


def safe_storage_path(name):

    if (
        not isinstance(name, str)
        or not name
        or os.path.basename(name) != name
        or "/" in name
        or "\\" in name
    ):
        return None

    root = os.path.realpath(
        UPLOAD_DIR
    )

    path = os.path.realpath(
        os.path.join(
            UPLOAD_DIR,
            name,
        )
    )

    try:

        if os.path.commonpath(
            [root, path]
        ) != root:
            return None

    except ValueError:
        return None

    return path


def delete_media_files(files):

    for item in files:

        path = safe_storage_path(
            item["storage_name"]
        )

        if not path:
            continue

        try:

            os.remove(path)

        except FileNotFoundError:
            pass

        except OSError:

            current_app.logger.warning(
                "Unable to remove stored media"
            )


def detect_type(header, supplied, filename):

    supplied = (
        supplied or ""
    ).lower().split(";")[0]

    guessed = (
        mimetypes.guess_type(filename)[0]
        or ""
    ).lower()

    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if header.startswith(
        b"\x89PNG\r\n\x1a\n"
    ):
        return "image/png"

    if header.startswith(
        (b"GIF87a", b"GIF89a")
    ):
        return "image/gif"

    if (
        len(header) >= 12
        and header[:4] == b"RIFF"
    ):

        if header[8:12] == b"WEBP":
            return "image/webp"

        if header[8:12] == b"WAVE":
            return "audio/wav"

    if header.startswith(
        b"\x1a\x45\xdf\xa3"
    ):

        if (
            supplied.startswith("audio/")
            or filename.lower().startswith("voice-")
        ):
            return "audio/webm"

        return "video/webm"

    if (
        len(header) >= 12
        and header[4:8] == b"ftyp"
    ):

        if (
            supplied.startswith("audio/")
            or filename.lower().endswith(".m4a")
        ):
            return "audio/mp4"

        return "video/mp4"

    if header.startswith(b"OggS"):
        return "audio/ogg"

    if (
        header.startswith(b"ID3")
        or (
            len(header) > 1
            and header[0] == 0xFF
            and header[1] & 0xE0 == 0xE0
        )
    ):
        return "audio/mpeg"

    if header.startswith(b"%PDF-"):
        return "application/pdf"

    if header.startswith(
        (b"PK\x03\x04", b"PK\x05\x06")
    ):

        if guessed in EXTENSIONS and (
            guessed.startswith(
                "application/vnd.openxmlformats"
            )
        ):
            return guessed

        return "application/zip"

    if b"\x00" not in header:

        if guessed in {
            "text/plain",
            "text/csv",
            "text/markdown",
            "application/json",
        }:
            return guessed

    return "application/octet-stream"


def media_kind(mime):

    for kind in (
        "image",
        "audio",
        "video",
    ):

        if mime.startswith(
            kind + "/"
        ):
            return kind

    return "file"


def existing_upload(current, client_id):

    if not client_id:
        return None

    row = one(
        """
        SELECT

            id,
            sender_id,
            receiver_id,
            body,
            client_id,
            created_at,
            delivered_at,
            read_at,
            edited_at

        FROM messages

        WHERE sender_id=?
        AND client_id=?
        """,
        (
            current,
            client_id,
        ),
    )

    if not row:
        return None

    attachment = one(
        """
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

        WHERE message_id=?
        """,
        (
            row["id"],
        ),
    )

    row["attachment"] = attachment

    return row


def register_media(app, auth_required, rate_ok):

    api = Blueprint(
        "zero_media",
        __name__,
    )

    @api.post("/api/media/send")
    @auth_required
    def send_media():

        current = int(g.user["id"])

        if not rate_ok(
            f"upload:{current}",
            15,
            60,
        ):
            return jsonify(
                error="Подожди перед следующей загрузкой"
            ), 429

        uploaded = request.files.get("file")

        if not uploaded or not uploaded.filename:

            return jsonify(
                error="Файл не выбран"
            ), 400

        try:

            receiver = int(
                request.form.get(
                    "receiver_id",
                    "",
                )
            )

        except (
            ValueError,
            TypeError,
        ):

            return jsonify(
                error="Некорректный собеседник"
            ), 400

        if not 1 <= receiver <= 2147483647:

            return jsonify(
                error="Некорректный собеседник"
            ), 400

        if blocked(current, receiver):

            return jsonify(
                error="Переписка заблокирована"
            ), 403

        if not one(
            """
            SELECT id FROM users
            WHERE id=?
            """,
            (receiver,),
        ):

            return jsonify(
                error="Собеседник не найден"
            ), 404

        client_id = request.form.get(
            "client_id",
            "",
        ).strip() or None

        if client_id and len(client_id) > 64:

            return jsonify(
                error="Некорректный ID сообщения"
            ), 400

        caption = request.form.get(
            "caption",
            "",
        ).strip()

        if len(caption) > 2000:

            return jsonify(
                error="Подпись слишком длинная"
            ), 400

        def duplicate(existing):

            if (
                existing["receiver_id"] != receiver
                or not existing["attachment"]
                or existing["body"] != caption
            ):

                return jsonify(
                    error="ID уже используется"
                ), 409

            return jsonify(
                ok=True,
                duplicate=True,
                message=existing,
            )

        old = existing_upload(
            current,
            client_id,
        )

        if old:
            return duplicate(old)

        original = os.path.basename(
            uploaded.filename.replace(
                "\\",
                "/",
            )
        )

        original = "".join(
            char for char in original
            if char.isprintable()
        )[:180]

        original = original or "file"

        temporary = None
        final_path = None
        committed = False

        try:

            total = 0
            header = b""

            with tempfile.NamedTemporaryFile(
                dir=UPLOAD_DIR,
                prefix=".zero-temp-",
                delete=False,
            ) as output:

                temporary = output.name

                while True:

                    chunk = uploaded.stream.read(
                        CHUNK_SIZE
                    )

                    if not chunk:
                        break

                    total += len(chunk)

                    if total > MAX_BYTES:

                        return jsonify(
                            error="Максимальный размер файла — 25 МБ"
                        ), 413

                    if len(header) < 8192:

                        header += chunk[
                            :8192 - len(header)
                        ]

                    output.write(chunk)

            if total == 0:

                return jsonify(
                    error="Нельзя отправить пустой файл"
                ), 400

            mime = detect_type(
                header,
                uploaded.mimetype,
                original,
            )

            kind = media_kind(mime)

            extension = EXTENSIONS.get(
                mime,
                ".bin",
            )

            stem = os.path.splitext(
                original
            )[0][:150] or "file"

            filename = (
                stem + extension
                if mime != "application/octet-stream"
                else original
            )

            storage = (
                uuid.uuid4().hex
                + extension
            )

            final_path = safe_storage_path(
                storage
            )

            if not final_path:
                raise ValueError(
                    "Invalid storage path"
                )

            os.replace(
                temporary,
                final_path,
            )

            temporary = None

            stamp = utc_now()

            with transaction():

                mid = insert_id(
                    """
                    INSERT INTO messages(

                        sender_id,
                        receiver_id,
                        body,
                        client_id,

                        delivered_at,
                        read_at

                    )

                    VALUES(?,?,?,?,?,?)
                    """,
                    (
                        current,
                        receiver,
                        caption,
                        client_id,

                        stamp
                        if current == receiver
                        else None,

                        stamp
                        if current == receiver
                        else None,
                    ),
                )

                aid = insert_id(
                    """
                    INSERT INTO attachments(

                        message_id,
                        owner_id,

                        filename,
                        mime,
                        size,

                        storage_name,
                        kind

                    )

                    VALUES(?,?,?,?,?,?,?)
                    """,
                    (
                        mid,
                        current,

                        filename,
                        mime,
                        total,

                        storage,
                        kind,
                    ),
                )

                conversation_event(
                    current,
                    receiver,
                    mid,
                    "message",
                )

                message = one(
                    """
                    SELECT

                        id,
                        sender_id,
                        receiver_id,
                        body,

                        client_id,
                        created_at,

                        delivered_at,
                        read_at,
                        edited_at

                    FROM messages
                    WHERE id=?
                    """,
                    (mid,),
                )

            committed = True

            message["attachment"] = {
                "id": aid,
                "message_id": mid,
                "filename": filename,
                "mime": mime,
                "kind": kind,
                "size": total,
            }

            message["favorite"] = False
            message["reactions"] = []

            return jsonify(
                ok=True,
                message=message,
            ), 201

        except Exception:

            db().rollback()

            previous = existing_upload(
                current,
                client_id,
            )

            if previous:
                return duplicate(previous)

            current_app.logger.exception(
                "ZERO media upload failed"
            )

            return jsonify(
                error="Не удалось сохранить файл"
            ), 500

        finally:

            if temporary:

                try:
                    os.remove(temporary)
                except OSError:
                    pass

            if final_path and not committed:

                try:
                    os.remove(final_path)
                except OSError:
                    pass

    @api.get("/api/media/<int:attachment_id>")
    @auth_required
    def get_media(attachment_id):

        current = int(g.user["id"])

        row = one(
            """
            SELECT

                a.storage_name,
                a.filename,
                a.mime,
                a.kind,

                m.sender_id,
                m.receiver_id

            FROM attachments a

            JOIN messages m
                ON m.id=a.message_id

            WHERE a.id=?

            AND (
                m.sender_id=?
                OR m.receiver_id=?
            )

            AND NOT EXISTS(
                SELECT 1 FROM hidden_messages h

                WHERE h.user_id=?
                AND h.message_id=m.id
            )
            """,
            (
                attachment_id,
                current,
                current,
                current,
            ),
        )

        if not row:

            return jsonify(
                error="Файл не найден"
            ), 404

        peer = (
            row["receiver_id"]
            if row["sender_id"] == current
            else row["sender_id"]
        )

        if blocked(current, peer):

            return jsonify(
                error="Файл недоступен"
            ), 403

        path = safe_storage_path(
            row["storage_name"]
        )

        if not path or not os.path.isfile(path):

            return jsonify(
                error="Файл отсутствует в хранилище"
            ), 404

        inline = (
            row["kind"] in {
                "image",
                "audio",
                "video",
            }

            and row["mime"] in EXTENSIONS
        )

        response = send_file(
            path,

            mimetype=(
                row["mime"]
                if inline
                else "application/octet-stream"
            ),

            as_attachment=not inline,

            download_name=row["filename"],

            conditional=True,

            max_age=0,
        )

        response.headers[
            "Cache-Control"
        ] = "private, no-store"

        return response

    app.register_blueprint(api)

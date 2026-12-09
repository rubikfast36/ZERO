import os
import re
import sqlite3
import secrets
import uuid
import mimetypes
import json
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, jsonify, g, send_file, render_template
from werkzeug.security import generate_password_hash, check_password_hash

ROOT = os.path.dirname(os.path.abspath(__file__))

def pick_db_path():
    # 1) путь из переменной окружения ZERO_DB_PATH (или старой NEXUS_DB_PATH)
    env = (os.environ.get("ZERO_DB_PATH") or os.environ.get("NEXUS_DB_PATH") or "").strip()
    if env:
        os.makedirs(os.path.dirname(os.path.abspath(env)), exist_ok=True)
        return env
    # 2) типичные папки постоянного хранилища, если они есть и доступны для записи
    for d in ("/data", "/app/data", "/mnt/data"):
        if os.path.isdir(d) and os.access(d, os.W_OK):
            return os.path.join(d, "nexus.db")
    # 3) запасной вариант: рядом с кодом (может стираться при обновлении!)
    return os.path.join(ROOT, "nexus.db")

DB_PATH = pick_db_path()

# Если задана DATABASE_URL (PostgreSQL), данные хранятся во внешней базе и не пропадают
# при обновлении приложения. Без неё используется SQLite-файл, как раньше.
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))
if PG:
    import psycopg2
    import psycopg2.extras
    DB_ERRORS = (psycopg2.IntegrityError,)
    print("ZERO database: PostgreSQL (DATABASE_URL)", flush=True)
else:
    DB_ERRORS = (sqlite3.IntegrityError,)
    print("ZERO database:", DB_PATH, flush=True)

class PGConn:
    """Тонкая обёртка, чтобы остальной код работал одинаково с SQLite и PostgreSQL."""
    def __init__(self):
        self.c = psycopg2.connect(DATABASE_URL, connect_timeout=15,
                                  cursor_factory=psycopg2.extras.RealDictCursor)
    def execute(self, sql, params=()):
        cur = self.c.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur
    def commit(self):
        self.c.commit()
    def rollback(self):
        self.c.rollback()
    def close(self):
        self.c.close()
app = Flask(__name__)

# Persistent media storage (configurable for hosting platforms).
def pick_upload_dir():
    env = (os.environ.get("ZERO_UPLOAD_DIR") or "").strip()
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    for d in ("/data/uploads", "/app/data/uploads", "/mnt/data/zero_uploads"):
        parent = os.path.dirname(d)
        if os.path.isdir(parent) and os.access(parent, os.W_OK):
            os.makedirs(d, exist_ok=True)
            return d
    d = os.path.join(ROOT, "uploads")
    os.makedirs(d, exist_ok=True)
    return d

UPLOAD_DIR = pick_upload_dir()
MAX_MEDIA_BYTES = 25 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = MAX_MEDIA_BYTES + 1024 * 1024
ALLOWED_MEDIA = {
    "image/jpeg", "image/png", "image/webp", "image/gif",
    "video/mp4", "video/webm", "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "application/pdf",
    "text/plain", "application/zip", "application/octet-stream", "text/csv", "application/json", "text/markdown", "application/rtf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

def db():
    if "db" not in g:
        if PG:
            g.db = PGConn()
        else:
            g.db = sqlite3.connect(DB_PATH, timeout=30)
            g.db.row_factory = sqlite3.Row
            # Stability settings: wait for locks, enforce relations, and reduce
            # write contention when multiple requests use the same SQLite file.
            g.db.execute("PRAGMA foreign_keys=ON")
            g.db.execute("PRAGMA busy_timeout=30000")
            g.db.execute("PRAGMA synchronous=NORMAL")
    return g.db

@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
    return response

@app.teardown_appcontext
def close_db(error):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()

def init_pg():
    TS = "to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD HH24:MI:SS')"
    conn = psycopg2.connect(DATABASE_URL, connect_timeout=15)
    cur = conn.cursor()
    cur.execute("SELECT pg_advisory_xact_lock(7342)")  # воркеры не мешают друг другу
    cur.execute("""CREATE TABLE IF NOT EXISTS users(
      id SERIAL PRIMARY KEY, username TEXT NOT NULL, password_hash TEXT NOT NULL,
      token TEXT UNIQUE, created_at TEXT NOT NULL DEFAULT %s,
      display_name TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '', bio TEXT NOT NULL DEFAULT '')""" % TS)
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_username_ci ON users(LOWER(username))")
    cur.execute("""CREATE TABLE IF NOT EXISTS messages(
      id SERIAL PRIMARY KEY,
      sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      receiver_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      body TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT %s)""" % TS)
    # --- миграции (безопасно запускать повторно) ---
    for col in ("client_id", "delivered_at", "read_at"):
        cur.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS %s TEXT" % col)
    for col, typ in (("online_text","TEXT NOT NULL DEFAULT ''"),("offline_text","TEXT NOT NULL DEFAULT ''"),("online_color","TEXT NOT NULL DEFAULT '#62dfa0'"),("offline_color","TEXT NOT NULL DEFAULT '#a69bbd'"),("show_custom_statuses","BOOLEAN NOT NULL DEFAULT TRUE"),("last_seen","TEXT"),("avatar_data","TEXT NOT NULL DEFAULT ''"),("cover_data","TEXT NOT NULL DEFAULT ''"),("theme_data","TEXT NOT NULL DEFAULT ''"),("typing_until","BIGINT NOT NULL DEFAULT 0"),("avatar_ring_color","TEXT NOT NULL DEFAULT '#8064bd'"),("avatar_ring_opacity","REAL NOT NULL DEFAULT 1"),("avatar_ring_width","INTEGER NOT NULL DEFAULT 5"),("animations_enabled","BOOLEAN NOT NULL DEFAULT TRUE"),("animations_config","TEXT NOT NULL DEFAULT '{}'"),("receipt_read_color","TEXT NOT NULL DEFAULT '#c6a8ff'")):
        cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS %s %s" % (col, typ))
    cur.execute("""CREATE TABLE IF NOT EXISTS attachments(
      id SERIAL PRIMARY KEY, message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
      owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, filename TEXT NOT NULL,
      mime TEXT NOT NULL, size BIGINT NOT NULL, storage_name TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT %s)""" % TS)
    cur.execute("CREATE INDEX IF NOT EXISTS attachments_message ON attachments(message_id)")
    cur.execute("""CREATE TABLE IF NOT EXISTS user_blocks(
      blocker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      blocked_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at TEXT NOT NULL DEFAULT %s, PRIMARY KEY(blocker_id,blocked_id),
      CHECK(blocker_id<>blocked_id))""" % TS)
    cur.execute("CREATE INDEX IF NOT EXISTS user_blocks_blocked ON user_blocks(blocked_id)")
    cur.execute("""CREATE TABLE IF NOT EXISTS sessions(
      token TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at TEXT NOT NULL DEFAULT %s)""" % TS)
    cur.execute("CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS messages_pair ON messages(sender_id, receiver_id, id)")
    cur.execute("CREATE INDEX IF NOT EXISTS messages_recv ON messages(receiver_id, sender_id, id)")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS messages_client ON messages(sender_id, client_id) WHERE client_id IS NOT NULL")
    cur.execute("INSERT INTO sessions(token,user_id) SELECT token,id FROM users WHERE token IS NOT NULL ON CONFLICT DO NOTHING")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT")
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TEXT")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email_uq ON users(email) WHERE email IS NOT NULL")
    cur.execute("""CREATE TABLE IF NOT EXISTS email_codes(
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      email TEXT NOT NULL, code_hash TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
      sent_at BIGINT NOT NULL, expires_at BIGINT NOT NULL)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS password_resets(
      id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      token_hash TEXT NOT NULL UNIQUE, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL, used_at BIGINT)""")
    cur.execute("CREATE INDEX IF NOT EXISTS password_resets_user ON password_resets(user_id)")
    cur.execute("""CREATE TABLE IF NOT EXISTS signups(
      email TEXT PRIMARY KEY, username TEXT NOT NULL, password_hash TEXT NOT NULL, code_hash TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0, sent_at BIGINT NOT NULL, expires_at BIGINT NOT NULL)""")
    conn.commit()
    conn.close()

def init_db():
    if PG:
        return init_pg()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      password_hash TEXT NOT NULL, token TEXT UNIQUE,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS messages(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      receiver_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      body TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)
    # Профили: добавляем колонки к существующей таблице, данные не теряются
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    for name in ("display_name", "status", "bio"):
        if name not in cols:
            try:
                conn.execute("ALTER TABLE users ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % name)
            except sqlite3.OperationalError:
                pass  # другой воркер уже добавил колонку
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    additions = {"online_text":"TEXT NOT NULL DEFAULT ''", "offline_text":"TEXT NOT NULL DEFAULT ''", "online_color":"TEXT NOT NULL DEFAULT '#62dfa0'", "offline_color":"TEXT NOT NULL DEFAULT '#a69bbd'", "show_custom_statuses":"INTEGER NOT NULL DEFAULT 1", "last_seen":"TEXT", "avatar_data":"TEXT NOT NULL DEFAULT ''", "cover_data":"TEXT NOT NULL DEFAULT ''", "theme_data":"TEXT NOT NULL DEFAULT ''", "typing_until":"INTEGER NOT NULL DEFAULT 0", "avatar_ring_color":"TEXT NOT NULL DEFAULT '#8064bd'", "avatar_ring_opacity":"REAL NOT NULL DEFAULT 1", "avatar_ring_width":"INTEGER NOT NULL DEFAULT 5", "animations_enabled":"INTEGER NOT NULL DEFAULT 1", "animations_config":"TEXT NOT NULL DEFAULT '{}'", "receipt_read_color":"TEXT NOT NULL DEFAULT '#c6a8ff'"}
    for name, definition in additions.items():
        if name not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN %s %s" % (name, definition))
    mcols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    for name in ("client_id", "delivered_at", "read_at"):
        if name not in mcols:
            try:
                conn.execute("ALTER TABLE messages ADD COLUMN %s TEXT" % name)
            except sqlite3.OperationalError:
                pass
    ucols2 = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    for name in ("email", "email_verified_at"):
        if name not in ucols2:
            try:
                conn.execute("ALTER TABLE users ADD COLUMN %s TEXT" % name)
            except sqlite3.OperationalError:
                pass  # другой воркер уже добавил колонку
    conn.commit()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS sessions(
      token TEXT PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
    CREATE TABLE IF NOT EXISTS attachments(
      id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
      owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, filename TEXT NOT NULL,
      mime TEXT NOT NULL, size INTEGER NOT NULL, storage_name TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS attachments_message ON attachments(message_id);
    CREATE TABLE IF NOT EXISTS user_blocks(
      blocker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      blocked_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(blocker_id,blocked_id), CHECK(blocker_id<>blocked_id));
    CREATE INDEX IF NOT EXISTS user_blocks_blocked ON user_blocks(blocked_id);
    CREATE INDEX IF NOT EXISTS messages_pair ON messages(sender_id, receiver_id, id);
    CREATE INDEX IF NOT EXISTS messages_recv ON messages(receiver_id, sender_id, id);
    CREATE UNIQUE INDEX IF NOT EXISTS messages_client ON messages(sender_id, client_id) WHERE client_id IS NOT NULL;
    CREATE UNIQUE INDEX IF NOT EXISTS users_email_uq ON users(email) WHERE email IS NOT NULL;
    CREATE TABLE IF NOT EXISTS email_codes(
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      email TEXT NOT NULL, code_hash TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
      sent_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS password_resets(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      token_hash TEXT NOT NULL UNIQUE, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, used_at INTEGER);
    CREATE INDEX IF NOT EXISTS password_resets_user ON password_resets(user_id);
    CREATE TABLE IF NOT EXISTS signups(
      email TEXT PRIMARY KEY, username TEXT NOT NULL, password_hash TEXT NOT NULL, code_hash TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0, sent_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);
    INSERT OR IGNORE INTO sessions(token,user_id) SELECT token,id FROM users WHERE token IS NOT NULL;
    """)
    conn.commit()
    conn.close()

# Инициализация БД при импорте модуля — работает и с `gunicorn app:app`, и с `python app.py`
init_db()

import time
import threading
from collections import deque
from werkzeug.exceptions import HTTPException

_rl = {}
_rl_lock = threading.Lock()

def rate_ok(key, limit, window):
    """Ограничение частоты (в памяти одного воркера): не больше limit запросов за window секунд."""
    now = time.monotonic()
    with _rl_lock:
        q = _rl.get(key)
        if q is None:
            q = _rl[key] = deque()
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(_rl) > 5000:
            for k in [k for k, v in _rl.items() if not v or now - v[-1] > 600]:
                del _rl[k]
        return True

def client_ip():
    xff = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return xff or request.remote_addr or "?"

TOO_MANY = ("Слишком часто, подожди немного", 429)

def create_session(user_id):
    token = secrets.token_urlsafe(32)
    db().execute("INSERT INTO sessions(token,user_id) VALUES(?,?)", (token, user_id))
    # храним не больше 10 последних входов на пользователя
    db().execute("""DELETE FROM sessions WHERE user_id=? AND token!=? AND token NOT IN
      (SELECT token FROM sessions WHERE user_id=? ORDER BY created_at DESC, token LIMIT 10)""",
      (user_id, token, user_id))
    return token

@app.errorhandler(Exception)
def on_error(e):
    if isinstance(e, HTTPException):
        if request.path.startswith("/api/"):
            return jsonify(error=e.description or "Ошибка"), e.code
        return e
    app.logger.exception("Необработанная ошибка")
    conn = g.get("db")
    if conn is not None:
        try:
            conn.rollback()
        except Exception:
            pass
    return jsonify(error="Ошибка сервера, попробуй ещё раз"), 500

def auth_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        user = None
        if token:
            user = db().execute("SELECT u.id,u.username,u.show_custom_statuses,u.online_text,u.offline_text,u.online_color,u.offline_color,u.last_seen FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (token,)).fetchone()
        if not user:
            return jsonify(error="Войди в аккаунт заново"), 401
        g.user = user
        g.token = token
        return fn(*args, **kwargs)
    return wrapped


# ZERO Studio: account-level theme sync. Theme payloads are data-only JSON;
# the server accepts a strict whitelist and never evaluates imported content.
_THEME_COLOR_KEYS = {"a1","a2","tx","mtx","other","bg1","bg2","bar","side1","side2",
                     "voiceIn","voiceOut","surface","panel","input","menu","line","icon",
                     "statusOn","statusOff","reply"}
_THEME_KEYS = _THEME_COLOR_KEYS | {"bubOp","angle","dim","bgBlur","bgMode","barOn","sideMode","img",
    "radius","msgWidth","fontScale","animations","surfaceOpacity","sideImg","sideAttach"}
_THEME_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_THEME_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$")

def _valid_theme_object(raw):
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in _THEME_COLOR_KEYS:
        value = raw.get(key)
        if isinstance(value, str) and _THEME_COLOR_RE.fullmatch(value):
            out[key] = value.lower()
    numeric = {"bubOp":(.3,1,1),"angle":(0,360,135),"dim":(0,.8,.35),
               "radius":(10,30,19),"msgWidth":(65,96,82),"fontScale":(.85,1.2,1),
               "surfaceOpacity":(.65,1,1),"bgBlur":(0,24,0)}
    for key,(lo,hi,default) in numeric.items():
        try: value=float(raw.get(key,default))
        except (TypeError,ValueError): value=default
        if not (value == value and abs(value) != float("inf")): value=default
        out[key]=max(lo,min(hi,value))
    out["angle"]=int(round(out["angle"]))
    out["bgMode"]=raw.get("bgMode") if raw.get("bgMode") in ("default","solid","gradient","image") else "default"
    out["sideMode"]=raw.get("sideMode") if raw.get("sideMode") in ("default","solid","gradient") else "default"
    out["barOn"]=raw.get("barOn") is True
    out["animations"]=raw.get("animations") is not False
    image=raw.get("img","")
    if isinstance(image,str) and len(image)<=700000 and _THEME_IMAGE_RE.fullmatch(image):
        out["img"]=image
    else:
        out["img"]=""
        if out["bgMode"]=="image": out["bgMode"]="default"
    side_image=raw.get("sideImg","")
    out["sideImg"]=side_image if isinstance(side_image,str) and len(side_image)<=700000 and _THEME_IMAGE_RE.fullmatch(side_image) else ""
    out["sideAttach"]=raw.get("sideAttach") is True
    return out

def _valid_theme_state(raw):
    if not isinstance(raw,dict) or set(raw)-{"g","c","s"}:
        return None
    result={"g":None,"c":{},"s":[]}
    if raw.get("g") is not None:
        result["g"]=_valid_theme_object(raw.get("g"))
        if result["g"] is None: return None
    chats=raw.get("c",{})
    if not isinstance(chats,dict) or len(chats)>500: return None
    for chat_id,theme in chats.items():
        key=str(chat_id)
        if not key.isdigit() or len(key)>20: return None
        cleaned=_valid_theme_object(theme)
        if cleaned is None: return None
        result["c"][key]=cleaned
    saved=raw.get("s",[])
    if not isinstance(saved,list) or len(saved)>30: return None
    for item in saved:
        if not isinstance(item,dict) or set(item)-{"id","n","t"}: return None
        theme=_valid_theme_object(item.get("t"))
        if theme is None: return None
        result["s"].append({"id":str(item.get("id",""))[:40],
                            "n":str(item.get("n","Тема"))[:40],"t":theme})
    return result

@app.get("/api/theme")
@auth_required
def get_account_theme():
    row=db().execute("SELECT theme_data FROM users WHERE id=?",(g.user["id"],)).fetchone()
    raw=(row["theme_data"] if row else "") or ""
    if not raw: return jsonify(theme=None)
    try:
        theme=_valid_theme_state(json.loads(raw))
    except (ValueError,TypeError):
        theme=None
    return jsonify(theme=theme)

@app.put("/api/theme")
@auth_required
def save_account_theme():
    raw=request.get_json(silent=True)
    try:
        encoded=json.dumps(raw,ensure_ascii=False,separators=(",",":"))
    except (TypeError,ValueError):
        return jsonify(error="Некорректная тема"),400
    if len(encoded.encode("utf-8"))>20000000:
        return jsonify(error="Размер темы превышает 20 МБ"),413
    cleaned=_valid_theme_state(raw)
    if cleaned is None:
        return jsonify(error="Структура темы содержит недопустимые значения"),400
    db().execute("UPDATE users SET theme_data=? WHERE id=?",
                 (json.dumps(cleaned,ensure_ascii=False,separators=(",",":")),g.user["id"]))
    db().commit()
    return jsonify(ok=True)


@app.get("/api/health")
def health():
    """Basic service/database health check for deployment monitoring."""
    try:
        db().execute("SELECT 1").fetchone()
        return jsonify(status="ok", database="ok"), 200
    except Exception:
        app.logger.exception("Health check database failure")
        return jsonify(status="error", database="error"), 503

@app.get("/")
def home():
    return render_template("index.html"), 200, {"Cache-Control": "no-cache"}

@app.post("/api/register")
def register():
    # Регистрация без почты закрыта: аккаунт создаётся через /api/register/start + /api/register/confirm
    return jsonify(error="Регистрация проходит с подтверждением почты. Обнови страницу"),400
    data=request.get_json(silent=True) or {}
    username=str(data.get("username","")).strip()
    password=str(data.get("password",""))
    if not 3<=len(username)<=20 or not username.replace("_","").isalnum():
        return jsonify(error="Имя: 3–20 символов, буквы, цифры и _"),400
    if len(password)<6:
        return jsonify(error="Пароль должен быть не короче 6 символов"),400
    if not rate_ok("reg:"+client_ip(),10,60):
        return jsonify(error=TOO_MANY[0]),TOO_MANY[1]
    try:
        sql="INSERT INTO users(username,password_hash) VALUES(?,?)"
        if PG:
            cur=db().execute(sql+" RETURNING id",(username,generate_password_hash(password)))
            new_id=cur.fetchone()["id"]
        else:
            cur=db().execute(sql,(username,generate_password_hash(password)))
            new_id=cur.lastrowid
        token=create_session(new_id)
        db().commit()
        return jsonify(token=token,user={"id":new_id,"username":username})
    except DB_ERRORS:
        db().rollback()
        return jsonify(error="Это имя уже занято"),409

@app.post("/api/login")
def login():
    data=request.get_json(silent=True) or {}
    username=str(data.get("username","")).strip()
    password=str(data.get("password",""))
    if not rate_ok("login:"+client_ip(),10,60):
        return jsonify(error=TOO_MANY[0]),TOO_MANY[1]
    if "@" in username:  # вход по привязанной почте (в именах символа @ быть не может)
        where,username="email=?",(norm_email(username) or "")
    else:
        where="LOWER(username)=LOWER(?)" if PG else "username=?"
    user=db().execute("SELECT * FROM users WHERE "+where,(username,)).fetchone()
    if not user or not check_password_hash(user["password_hash"],password):
        return jsonify(error="Неверное имя или пароль"),401
    token=create_session(user["id"])
    db().commit()
    return jsonify(token=token,user={"id":user["id"],"username":user["username"]})

@app.post("/api/logout")
@auth_required
def logout():
    db().execute("DELETE FROM sessions WHERE token=?",(g.token,));db().commit()
    return jsonify(ok=True)

def is_blocked_between(a,b):
    return bool(db().execute("SELECT 1 FROM user_blocks WHERE (blocker_id=? AND blocked_id=?) OR (blocker_id=? AND blocked_id=?) LIMIT 1",(a,b,b,a)).fetchone())

@app.post("/api/block/<int:other_id>")
@auth_required
def block_user(other_id):
    uid=g.user["id"]
    if other_id==uid:return jsonify(error="Нельзя заблокировать самого себя"),400
    if not db().execute("SELECT id FROM users WHERE id=?",(other_id,)).fetchone():return jsonify(error="Пользователь не найден"),404
    db().execute("INSERT INTO user_blocks(blocker_id,blocked_id) VALUES(?,?) ON CONFLICT DO NOTHING",(uid,other_id))
    db().commit()
    return jsonify(ok=True,blocked=True)

@app.delete("/api/block/<int:other_id>")
@auth_required
def unblock_user(other_id):
    db().execute("DELETE FROM user_blocks WHERE blocker_id=? AND blocked_id=?",(g.user["id"],other_id))
    db().commit()
    return jsonify(ok=True,blocked=False)

@app.get("/api/block/<int:other_id>")
@auth_required
def block_status(other_id):
    uid=g.user["id"]
    mine=bool(db().execute("SELECT 1 FROM user_blocks WHERE blocker_id=? AND blocked_id=?",(uid,other_id)).fetchone())
    theirs=bool(db().execute("SELECT 1 FROM user_blocks WHERE blocker_id=? AND blocked_id=?",(other_id,uid)).fetchone())
    return jsonify(blocked_by_me=mine,blocked_me=theirs,blocked=mine or theirs)

@app.get("/api/blocks")
@auth_required
def list_blocked_users():
    rows=db().execute("""SELECT u.id,u.username,u.display_name,u.status,b.created_at AS blocked_at
      FROM user_blocks b JOIN users u ON u.id=b.blocked_id
      WHERE b.blocker_id=? ORDER BY b.created_at DESC,u.id DESC""",(g.user["id"],)).fetchall()
    return jsonify(users=[dict(r) for r in rows])

@app.post("/api/typing/<int:other_id>")
@auth_required
def set_typing(other_id):
    uid=g.user["id"]
    if other_id==uid or is_blocked_between(uid,other_id):return jsonify(ok=False),403
    if PG:
        db().execute("UPDATE users SET typing_until=(EXTRACT(EPOCH FROM CURRENT_TIMESTAMP)::BIGINT+6) WHERE id=?",(uid,))
    else:
        db().execute("UPDATE users SET typing_until=(CAST(strftime('%s','now') AS INTEGER)+6) WHERE id=?",(uid,))
    db().commit()
    return jsonify(ok=True)

@app.get("/api/typing/<int:other_id>")
@auth_required
def get_typing(other_id):
    if is_blocked_between(g.user["id"],other_id):return jsonify(typing=False)
    row=db().execute("SELECT typing_until FROM users WHERE id=?",(other_id,)).fetchone()
    try: active=int(row["typing_until"] or 0)>int(time.time())
    except (TypeError,ValueError): active=False
    return jsonify(typing=active)

@app.get("/api/users")
@auth_required
def users():
    rows=db().execute("SELECT id,username,display_name,status,CASE WHEN ? THEN online_text ELSE '' END AS online_text,CASE WHEN ? THEN offline_text ELSE '' END AS offline_text,online_color,offline_color,show_custom_statuses,last_seen,avatar_data FROM users WHERE id!=? AND id NOT IN (SELECT blocked_id FROM user_blocks WHERE blocker_id=?) AND id NOT IN (SELECT blocker_id FROM user_blocks WHERE blocked_id=?) ORDER BY id DESC LIMIT 200",(bool(g.user["show_custom_statuses"]),bool(g.user["show_custom_statuses"]),g.user["id"],g.user["id"],g.user["id"])).fetchall()
    result=[dict(r) for r in rows]
    for item in result: item["is_online"] = presence_is_online(item.get("last_seen"))
    return jsonify(users=result)

@app.get("/api/chats")
@auth_required
def chats():
    uid=g.user["id"]
    rows=db().execute("""SELECT u.id,u.username,u.display_name,u.status,
      CASE WHEN ? THEN u.online_text ELSE '' END AS online_text,
      CASE WHEN ? THEN u.offline_text ELSE '' END AS offline_text,
      u.online_color,u.offline_color,u.show_custom_statuses,u.last_seen,u.avatar_data,
      m.body AS last_body,m.sender_id AS last_sender,m.created_at AS last_at,
      (SELECT COUNT(*) FROM messages um WHERE um.sender_id=u.id AND um.receiver_id=? AND um.read_at IS NULL) AS unread_count
      FROM messages m JOIN users u ON u.id=CASE WHEN m.sender_id=? THEN m.receiver_id ELSE m.sender_id END
      WHERE m.id IN (SELECT MAX(id) FROM messages WHERE (sender_id=? OR receiver_id=?) AND NOT (sender_id=? AND receiver_id=?)
        GROUP BY CASE WHEN sender_id=? THEN receiver_id ELSE sender_id END)
        AND u.id NOT IN (SELECT blocked_id FROM user_blocks WHERE blocker_id=?)
        AND u.id NOT IN (SELECT blocker_id FROM user_blocks WHERE blocked_id=?)
      ORDER BY unread_count DESC,m.id DESC LIMIT 200""",
      (bool(g.user["show_custom_statuses"]),bool(g.user["show_custom_statuses"]),uid,uid,uid,uid,uid,uid,uid,uid,uid)).fetchall()
    result=[dict(r) for r in rows]
    for item in result: item["is_online"] = presence_is_online(item.get("last_seen"))
    return jsonify(chats=result)

def presence_is_online(value):
    if not value:
        return False
    try:
        raw = str(value).strip().replace("Z", "+00:00")
        # PostgreSQL may return a UTC offset as +00 rather than +00:00.
        import re
        raw = re.sub(r"([+-]\d{2})$", r"\1:00", raw)
        stamp = datetime.fromisoformat(raw.replace(" ", "T"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()
        return 0 <= age < 60
    except (TypeError, ValueError, OverflowError):
        return False

PROFILE_SQL="SELECT id,username,display_name,status,bio,created_at,online_text,offline_text,online_color,offline_color,show_custom_statuses,last_seen,avatar_data,cover_data,avatar_ring_color,avatar_ring_opacity,avatar_ring_width,animations_enabled,animations_config,receipt_read_color FROM users WHERE id=?"

@app.get("/api/profile/<int:uid>")
@auth_required
def get_profile(uid):
    # A block must also protect profile data when the endpoint is called directly.
    if uid != g.user["id"] and is_blocked_between(g.user["id"], uid):
        return jsonify(error="Пользователь не найден"),404
    row=db().execute(PROFILE_SQL,(uid,)).fetchone()
    if not row:
        return jsonify(error="Пользователь не найден"),404
    profile=dict(row)
    profile["is_online"] = (uid == g.user["id"]) or presence_is_online(profile.get("last_seen"))
    if uid != g.user["id"] and not bool(g.user["show_custom_statuses"]):
        profile["online_text"]=""
        profile["offline_text"]=""
    return jsonify(profile=profile)

@app.post("/api/presence")
@auth_required
def update_presence():
    db().execute("UPDATE users SET last_seen=CAST(CURRENT_TIMESTAMP AS TEXT) WHERE id=?",(g.user["id"],))
    db().commit()
    row=db().execute("SELECT last_seen FROM users WHERE id=?",(g.user["id"],)).fetchone()
    return jsonify(last_seen=row["last_seen"])

@app.put("/api/me")
@auth_required
def update_me():
    data=request.get_json(silent=True) or {}
    display_name=" ".join(str(data.get("display_name","")).split())
    status=" ".join(str(data.get("status","")).split())
    bio=str(data.get("bio","")).strip()
    online_text=" ".join(str(data.get("online_text","")).split())
    offline_text=" ".join(str(data.get("offline_text","")).split())
    online_color=str(data.get("online_color","#62dfa0"))
    offline_color=str(data.get("offline_color","#a69bbd"))
    show_custom=bool(data.get("show_custom_statuses",True))
    avatar_data=str(data.get("avatar_data", ""))
    cover_data=str(data.get("cover_data", ""))
    ring_color=str(data.get("avatar_ring_color","#8064bd"))
    receipt_read_color=str(data.get("receipt_read_color","#c6a8ff"))
    try: ring_opacity=max(0.0,min(1.0,float(data.get("avatar_ring_opacity",1))))
    except (TypeError,ValueError): ring_opacity=1.0
    try: ring_width=max(0,min(12,int(data.get("avatar_ring_width",5))))
    except (TypeError,ValueError): ring_width=5
    import re
    if not re.fullmatch(r"#[0-9a-fA-F]{6}",online_color): online_color="#62dfa0"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}",ring_color): ring_color="#8064bd"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}",offline_color): offline_color="#a69bbd"
    if not re.fullmatch(r"#[0-9a-fA-F]{6}",receipt_read_color): receipt_read_color="#c6a8ff"
    if len(online_text)>32 or len(offline_text)>32:
        return jsonify(error="Текст статуса: не более 32 символов"),400
    for image_value, limit in ((avatar_data, 200000), (cover_data, 800000)):
        if image_value and (len(image_value)>limit or not re.fullmatch(r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+", image_value)):
            return jsonify(error="Фото должно быть PNG, JPG или WebP и не больше 550 КБ"),400
    if len(display_name)>32:
        return jsonify(error="Имя: не более 32 символов"),400
    if len(status)>60:
        return jsonify(error="Статус: не более 60 символов"),400
    if len(bio)>300:
        return jsonify(error="О себе: не более 300 символов"),400
    animations_enabled=bool(data.get("animations_enabled",False))
    raw_animation_config=data.get("animations_config",{})
    if isinstance(raw_animation_config,str):
        try: raw_animation_config=json.loads(raw_animation_config)
        except (TypeError,ValueError): raw_animation_config={}
    if not isinstance(raw_animation_config,dict): raw_animation_config={}
    animation_keys={"chat_selection","screen_transitions","tab_transitions","message_appearance","message_delete","windows","button_effects","branding","unread","loading","recording","media_playback"}
    legacy_map={"chat_selection":"chat_list","screen_transitions":"navigation","tab_transitions":"effects","message_appearance":"messages","message_delete":"effects","windows":"panels","button_effects":"controls","branding":"decoration","unread":"indicators","loading":"loading","recording":"indicators","media_playback":"media"}
    normalized_animation_config={}
    for key in animation_keys:
        legacy=legacy_map[key]
        normalized_animation_config[key]=bool(raw_animation_config.get(key,raw_animation_config.get(legacy,False)))
    animations_config=json.dumps(normalized_animation_config,separators=(",",":"))
    db().execute("UPDATE users SET display_name=?,status=?,bio=?,online_text=?,offline_text=?,online_color=?,offline_color=?,show_custom_statuses=?,avatar_data=?,cover_data=?,avatar_ring_color=?,avatar_ring_opacity=?,avatar_ring_width=?,animations_enabled=?,animations_config=?,receipt_read_color=? WHERE id=?",(display_name,status,bio,online_text,offline_text,online_color,offline_color,show_custom,avatar_data,cover_data,ring_color,ring_opacity,ring_width,animations_enabled,animations_config,receipt_read_color,g.user["id"]))
    db().commit()
    row=db().execute(PROFILE_SQL,(g.user["id"],)).fetchone()
    return jsonify(profile=dict(row))

@app.get("/api/notifications")
@auth_required
def get_notifications():
    uid=g.user["id"]
    after=request.args.get("after")
    if after is None:
        row=db().execute("SELECT COALESCE(MAX(id),0) AS cursor FROM messages").fetchone()
        return jsonify(cursor=int(row["cursor"] or 0),notifications=[])
    try: after_id=max(0,int(after))
    except (TypeError,ValueError): return jsonify(error="Некорректный курсор"),400
    # Capture the upper bound first. Messages committed after this point remain
    # above the returned cursor and will be picked up on the next poll.
    mx=db().execute("SELECT COALESCE(MAX(id),0) AS cursor FROM messages").fetchone()
    cursor=int(mx["cursor"] or 0)
    rows=db().execute("""SELECT m.id,m.sender_id,m.body,m.created_at,u.username,u.display_name,
      a.kind AS kind FROM messages m JOIN users u ON u.id=m.sender_id
      LEFT JOIN attachments a ON a.message_id=m.id
      WHERE m.receiver_id=? AND m.id>? AND m.id<=?
        AND m.sender_id NOT IN (SELECT blocked_id FROM user_blocks WHERE blocker_id=?)
        AND m.sender_id NOT IN (SELECT blocker_id FROM user_blocks WHERE blocked_id=?)
      ORDER BY m.id ASC LIMIT 50""",(uid,after_id,cursor,uid,uid)).fetchall()
    items=[dict(r) for r in rows]
    if items:
        delivered_ids=[int(item["id"]) for item in items]
        marks=','.join('?' for _ in delivered_ids)
        db().execute("UPDATE messages SET delivered_at=COALESCE(delivered_at,CAST(CURRENT_TIMESTAMP AS TEXT)) WHERE receiver_id=? AND id IN ("+marks+") AND delivered_at IS NULL",[uid]+delivered_ids)
        db().commit()
    if len(items)>=50: cursor=int(items[-1]["id"])
    return jsonify(cursor=cursor,notifications=items)

@app.get("/api/messages/<int:other_id>")
@auth_required
def get_messages(other_id):
    uid=g.user["id"]
    if other_id!=uid and is_blocked_between(uid,other_id):return jsonify(error="Переписка недоступна"),403
    if other_id!=uid and not db().execute("SELECT id FROM users WHERE id=?",(other_id,)).fetchone():
        return jsonify(error="Пользователь не найден"),404
    # Fetching a conversation on the recipient's device confirms delivery.
    db().execute("UPDATE messages SET delivered_at=COALESCE(delivered_at,CAST(CURRENT_TIMESTAMP AS TEXT)) WHERE sender_id=? AND receiver_id=? AND delivered_at IS NULL",(other_id,uid))
    db().commit()
    rows=db().execute("""SELECT id,sender_id,receiver_id,body,created_at,client_id,delivered_at,read_at FROM messages
      WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?)
      ORDER BY id DESC LIMIT 100""",(uid,other_id,other_id,uid)).fetchall()
    out=[dict(r) for r in reversed(rows)]
    if out:
        ids=[int(m["id"]) for m in out]
        marks=','.join('?' for _ in ids)
        ats=db().execute("SELECT id,message_id,filename,mime,size,kind FROM attachments WHERE message_id IN ("+marks+")",ids).fetchall()
        bymsg={int(a["message_id"]):dict(a) for a in ats}
        for m in out:m["attachment"]=bymsg.get(int(m["id"]))
    return jsonify(messages=out)

@app.post("/api/messages/<int:other_id>/read")
@auth_required
def mark_messages_read(other_id):
    uid=g.user["id"]
    if other_id != uid and is_blocked_between(uid, other_id):
        return jsonify(error="Переписка недоступна"),404
    if other_id!=uid and not db().execute("SELECT id FROM users WHERE id=?",(other_id,)).fetchone():
        return jsonify(error="Пользователь не найден"),404
    # Mark incoming messages delivered and read when the receiver opens this chat.
    db().execute("UPDATE messages SET read_at=COALESCE(read_at,CAST(CURRENT_TIMESTAMP AS TEXT)) WHERE sender_id=? AND receiver_id=? AND read_at IS NULL",(other_id,uid))
    db().commit()
    return jsonify(ok=True)

@app.post("/api/media/send")
@auth_required
def send_media():
    f=request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Файл не выбран"),400
    receiver_raw=request.form.get("receiver_id","")
    try: receiver=int(receiver_raw)
    except (TypeError,ValueError): return jsonify(error="Некорректный собеседник"),400
    uid=g.user["id"]
    if not db().execute("SELECT id FROM users WHERE id=?",(receiver,)).fetchone():
        return jsonify(error="Пользователь не найден"),404
    if is_blocked_between(uid,receiver):return jsonify(error="Нельзя отправить файл: пользователь заблокирован"),403
    if not rate_ok("upload:%s"%uid,10,60):return jsonify(error=TOO_MANY[0]),TOO_MANY[1]
    # Read at most the configured limit + one byte; never trust declared MIME alone.
    raw=f.stream.read(MAX_MEDIA_BYTES+1)
    if len(raw)>MAX_MEDIA_BYTES:return jsonify(error="Файл больше 25 МБ"),413
    original_name=os.path.basename(f.filename.replace("\\","/"))[:180] or "file"
    guessed_mime=(mimetypes.guess_type(original_name)[0] or "").lower()
    supplied_mime=(f.mimetype or "").lower().split(";",1)[0].strip()
    if supplied_mime in ("", "application/octet-stream", "binary/octet-stream"):
        mime=guessed_mime or "application/octet-stream"
    else:
        mime=supplied_mime
    mime={"application/x-zip-compressed":"application/zip","application/x-pdf":"application/pdf","audio/x-wav":"audio/wav","audio/wave":"audio/wav"}.get(mime,mime)
    if mime not in ALLOWED_MEDIA:
        mime="application/octet-stream"
    # Validate file signatures, not just the browser-provided MIME type.
    signatures={
        "image/jpeg":raw.startswith(b"\xff\xd8\xff"),
        "image/png":raw.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp":len(raw)>=12 and raw[:4]==b"RIFF" and raw[8:12]==b"WEBP",
        "image/gif":raw.startswith((b"GIF87a",b"GIF89a")),
        "video/mp4":len(raw)>=12 and raw[4:8]==b"ftyp",
        "video/webm":raw.startswith(b"\x1a\x45\xdf\xa3"),
        "audio/webm":raw.startswith(b"\x1a\x45\xdf\xa3"),
        "audio/ogg":raw.startswith(b"OggS"),
        "audio/mp4":len(raw)>=12 and raw[4:8]==b"ftyp",
        "audio/mpeg":raw.startswith(b"ID3") or (len(raw)>1 and raw[0]==0xFF and (raw[1]&0xE0)==0xE0),
        "audio/wav":len(raw)>=12 and raw[:4]==b"RIFF" and raw[8:12]==b"WAVE",
        "application/pdf":raw.startswith(b"%PDF-"),
        "application/zip":raw.startswith(b"PK\x03\x04"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document":raw.startswith(b"PK\x03\x04"),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":raw.startswith(b"PK\x03\x04"),
        "text/plain":b"\x00" not in raw[:8192],
    }
    if mime in signatures and not signatures[mime]:
        mime="application/octet-stream"
    filename=original_name
    canonical_ext={"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif","video/mp4":".mp4","video/webm":".webm","audio/webm":".webm","audio/ogg":".ogg","audio/mp4":".m4a","audio/mpeg":".mp3","audio/wav":".wav","application/pdf":".pdf","text/plain":".txt","application/zip":".zip","application/vnd.openxmlformats-officedocument.wordprocessingml.document":".docx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":".xlsx"}
    ext=canonical_ext.get(mime,os.path.splitext(filename)[1].lower()[:10] or ".bin")
    stem=os.path.splitext(filename)[0][:150] or "file"
    filename=stem+ext
    kind="image" if mime.startswith("image/") else "video" if mime.startswith("video/") else "audio" if mime.startswith("audio/") else "file"
    client_id=str(request.form.get("client_id","")).strip() or None
    if client_id and len(client_id)>64:return jsonify(error="Некорректный ID"),400
    if client_id:
        old=db().execute("SELECT id,sender_id,receiver_id,body,created_at,client_id,delivered_at,read_at FROM messages WHERE sender_id=? AND client_id=?",(uid,client_id)).fetchone()
        if old:
            at=db().execute("SELECT id,message_id,filename,mime,size,kind FROM attachments WHERE message_id=?",(old["id"],)).fetchone()
            return jsonify(ok=True,duplicate=True,message={**dict(old),"attachment":dict(at) if at else None}),200
    storage=uuid.uuid4().hex+os.path.splitext(filename)[1].lower()[:10]
    path=os.path.join(UPLOAD_DIR,storage)
    try:
        with open(path,"xb") as out:out.write(raw)

        body=str(request.form.get("caption","")).strip()[:2000]
        if PG:
            row=db().execute("INSERT INTO messages(sender_id,receiver_id,body,client_id) VALUES(?,?,?,?) RETURNING id,created_at",(uid,receiver,body,client_id)).fetchone()
            mid=row["id"]
            att=db().execute("INSERT INTO attachments(message_id,owner_id,filename,mime,size,storage_name,kind) VALUES(?,?,?,?,?,?,?) RETURNING id",(mid,uid,filename,mime,len(raw),storage,kind)).fetchone()
            aid=att["id"]
        else:
            cur=db().execute("INSERT INTO messages(sender_id,receiver_id,body,client_id) VALUES(?,?,?,?)",(uid,receiver,body,client_id))
            mid=cur.lastrowid
            cur=db().execute("INSERT INTO attachments(message_id,owner_id,filename,mime,size,storage_name,kind) VALUES(?,?,?,?,?,?,?)",(mid,uid,filename,mime,len(raw),storage,kind))
            aid=cur.lastrowid
            row=db().execute("SELECT id,created_at FROM messages WHERE id=?",(mid,)).fetchone()
        db().commit()
    except Exception:
        db().rollback()
        # If two retries raced with the same client_id, return the first committed message.
        raced=None
        if client_id:
            try:raced=db().execute("SELECT id,sender_id,receiver_id,body,created_at,client_id,delivered_at,read_at FROM messages WHERE sender_id=? AND client_id=?",(uid,client_id)).fetchone()
            except Exception:db().rollback()
        try:os.remove(path)
        except OSError:pass
        if raced:
            at=db().execute("SELECT id,message_id,filename,mime,size,kind FROM attachments WHERE message_id=?",(raced["id"],)).fetchone()
            return jsonify(ok=True,duplicate=True,message={**dict(raced),"attachment":dict(at) if at else None}),200
        app.logger.exception("Media upload failed")
        return jsonify(error="Не удалось сохранить файл"),500
    msg={"id":mid,"sender_id":uid,"receiver_id":receiver,"body":body,"created_at":row["created_at"],"client_id":client_id,"delivered_at":None,"read_at":None,"attachment":{"id":aid,"message_id":mid,"filename":filename,"mime":mime,"size":len(raw),"kind":kind}}
    return jsonify(ok=True,message=msg),201

@app.get("/api/media/<int:attachment_id>")
@auth_required
def get_media(attachment_id):
    row=db().execute("SELECT a.storage_name,a.filename,a.mime,m.sender_id,m.receiver_id FROM attachments a JOIN messages m ON m.id=a.message_id WHERE a.id=?",(attachment_id,)).fetchone()
    uid=g.user["id"]
    if not row or uid not in (row["sender_id"],row["receiver_id"]):return jsonify(error="Файл не найден"),404
    path=os.path.join(UPLOAD_DIR,row["storage_name"])
    if not os.path.isfile(path):return jsonify(error="Файл отсутствует в хранилище"),404
    return send_file(path,mimetype=row["mime"],as_attachment=(not row["mime"].startswith(("image/","video/"))),download_name=row["filename"],conditional=True)

@app.post("/api/messages")
@auth_required
def send_message():
    data=request.get_json(silent=True) or {}
    receiver=data.get("receiver_id");body=str(data.get("body","")).strip()
    client_id=data.get("client_id")
    if client_id is not None:
        client_id=str(client_id).strip()
        if not 1<=len(client_id)<=64:
            return jsonify(error="Некорректный идентификатор сообщения"),400
    if not isinstance(receiver,int) or isinstance(receiver,bool):
        return jsonify(error="Некорректный собеседник"),400
    if not body or len(body)>2000:
        return jsonify(error="Сообщение должно быть от 1 до 2000 символов"),400
    uid=g.user["id"]
    if is_blocked_between(uid,receiver):return jsonify(error="Переписка недоступна: один из пользователей заблокировал другого"),403
    def existing():
        return db().execute("SELECT id,sender_id,receiver_id,body,created_at,client_id,delivered_at,read_at FROM messages WHERE sender_id=? AND client_id=?",(uid,client_id)).fetchone()
    if client_id:
        row=existing()
        if row:  # повторная отправка того же сообщения — дубликат не создаём
            return jsonify(ok=True,message=dict(row),duplicate=True),200
    if not rate_ok("msg:%s"%uid,30,10):
        return jsonify(error=TOO_MANY[0]),TOO_MANY[1]
    if not db().execute("SELECT id FROM users WHERE id=?",(receiver,)).fetchone():
        return jsonify(error="Пользователь не найден"),404
    sql="INSERT INTO messages(sender_id,receiver_id,body,client_id) VALUES(?,?,?,?)"
    try:
        if PG:
            row=db().execute(sql+" RETURNING id,created_at",(uid,receiver,body,client_id)).fetchone()
        else:
            cur=db().execute(sql,(uid,receiver,body,client_id))
            row=db().execute("SELECT id,created_at FROM messages WHERE id=?",(cur.lastrowid,)).fetchone()
        db().commit()
    except DB_ERRORS:
        db().rollback()
        row2=existing() if client_id else None
        if row2:
            return jsonify(ok=True,message=dict(row2),duplicate=True),200
        return jsonify(error="Не удалось сохранить сообщение"),409
    msg={"id":row["id"],"sender_id":uid,"receiver_id":receiver,"body":body,"created_at":row["created_at"],
         "client_id":client_id,"delivered_at":None,"read_at":None}
    return jsonify(ok=True,message=msg),201


@app.patch("/api/messages/<int:message_id>")
@auth_required
def edit_message(message_id):
    data=request.get_json(silent=True) or {}
    body=str(data.get("body", "")).strip()
    if not body or len(body)>2000:return jsonify(error="Сообщение должно быть от 1 до 2000 символов"),400
    uid=g.user["id"]
    row=db().execute("SELECT id,sender_id FROM messages WHERE id=?",(message_id,)).fetchone()
    if not row:return jsonify(error="Сообщение не найдено"),404
    if row["sender_id"]!=uid:return jsonify(error="Можно редактировать только свои сообщения"),403
    db().execute("UPDATE messages SET body=? WHERE id=? AND sender_id=?",(body,message_id,uid));db().commit()
    return jsonify(ok=True)

@app.delete("/api/messages/<int:message_id>")
@auth_required
def delete_message(message_id):
    uid=g.user["id"]
    row=db().execute("SELECT id,sender_id FROM messages WHERE id=?",(message_id,)).fetchone()
    if not row:return jsonify(error="Сообщение не найдено"),404
    if row["sender_id"]!=uid:return jsonify(error="Удалять у всех можно только свои сообщения"),403
    at=db().execute("SELECT storage_name FROM attachments WHERE message_id=?",(message_id,)).fetchall()
    db().execute("DELETE FROM attachments WHERE message_id=?",(message_id,))
    db().execute("DELETE FROM messages WHERE id=? AND sender_id=?",(message_id,uid));db().commit()
    for a in at:
        try:os.remove(os.path.join(UPLOAD_DIR,a["storage_name"]))
        except OSError:pass
    return jsonify(ok=True)

# =====================================================================
# Электронная почта и восстановление пароля
# =====================================================================
import re as _re
import json as _json
import html as _html
import hashlib
import hmac
import smtplib
import ssl
from email.message import EmailMessage

CODE_TTL = 600            # код подтверждения живёт 10 минут
CODE_RESEND = 60          # повторная отправка кода не чаще раза в минуту
CODE_MAX_ATTEMPTS = 5     # неверных вводов кода до его сгорания
RESET_TTL = 1800          # ссылка восстановления живёт 30 минут
RESET_MAX_PER_HOUR = 3    # не больше 3 писем восстановления в час на аккаунт

_EMAIL_RE = _re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")


class MailError(Exception):
    """Письмо не отправлено. Текст можно показывать пользователю."""


def now_ts():
    return int(time.time())


def norm_email(value):
    e = str(value or "").strip().lower()
    if len(e) > 254 or not _EMAIL_RE.match(e):
        return None
    local = e.split("@", 1)[0]
    if ".." in e or local.startswith(".") or local.endswith("."):
        return None
    return e


def mail_config():
    """Совместимый интерфейс: логин SMTP, адрес отправителя и базовый URL ZERO."""
    user = os.environ.get("SMTP_USER", "").strip()
    sender = (os.environ.get("SMTP_FROM", "").strip() or user)
    base = os.environ.get("ZERO_BASE_URL", "").strip().rstrip("/")
    return user, sender, base


def smtp_settings():
    """Параметры Gmail SMTP. Пробелы в пароле приложения удаляются."""
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    try:
        port = int(os.environ.get("SMTP_PORT", "587").strip())
    except (TypeError, ValueError):
        port = 587
    user, sender, _ = mail_config()
    password = os.environ.get("SMTP_PASSWORD", "").replace(" ", "").strip()
    return host, port, user, password, sender


def mail_ready(need_base=False):
    host, port, user, password, sender = smtp_settings()
    base = mail_config()[2]
    valid_port = 1 <= port <= 65535
    return bool(host and valid_port and user and password and sender and
                (base or not need_base))


def send_mail(to, subject, text, html_body):
    """Отправка писем через SMTP (Gmail). Использует только стандартную библиотеку Python."""
    host, port, user, password, sender = smtp_settings()
    if not (host and 1 <= port <= 65535 and user and password and sender):
        app.logger.error("Почта не настроена: проверь SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD и SMTP_FROM")
        raise MailError("Отправка писем не настроена на сервере. Проверь переменные SMTP в настройках ZERO")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text or "")
    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(host, port, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(user, password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        app.logger.exception("Gmail SMTP отклонил авторизацию")
        raise MailError("Gmail не принял авторизацию. Проверь адрес и пароль приложения в переменных SMTP")
    except smtplib.SMTPRecipientsRefused:
        app.logger.exception("Gmail SMTP отклонил адрес получателя")
        raise MailError("Gmail не принял адрес получателя. Проверь правильность электронной почты")
    except (smtplib.SMTPException, OSError):
        app.logger.exception("Не удалось отправить письмо через Gmail SMTP")
        raise MailError("Не удалось отправить письмо через Gmail. Попробуй позже")


def _mail_html(title, lead, big, foot):
    return ("<div style=\"font-family:Arial,sans-serif;background:#0a0a10;color:#f3f3f9;padding:28px\">"
            "<div style=\"max-width:460px;margin:auto;background:#12121a;border:1px solid #272736;border-radius:16px;padding:26px\">"
            "<div style=\"font-size:22px;font-weight:700;color:#a67bff;letter-spacing:2px\">ZERO</div>"
            "<h2 style=\"margin:18px 0 8px\">%s</h2><p style=\"color:#b9bacd\">%s</p>%s"
            "<p style=\"color:#8e90a6;font-size:12px;margin-top:22px\">%s</p></div></div>"
            % (_html.escape(title), _html.escape(lead), big, _html.escape(foot)))


def _hash_code(uid, email, code):
    return hashlib.sha256(("%d:%s:%s" % (uid, email, code)).encode("utf-8")).hexdigest()


def _hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _too_many():
    return jsonify(error=TOO_MANY[0]), TOO_MANY[1]


# ---------- привязка почты ----------

@app.get("/api/email")
@auth_required
def email_status():
    uid = g.user["id"]
    row = db().execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()
    pend = db().execute("SELECT email,expires_at FROM email_codes WHERE user_id=?", (uid,)).fetchone()
    pending = pend["email"] if pend and int(pend["expires_at"]) > now_ts() else None
    return jsonify(email=row["email"] or None, verified=bool(row["email"]),
                   pending_email=pending, configured=mail_ready())


@app.post("/api/email/request")
@auth_required
def email_request_code():
    uid = g.user["id"]
    if not rate_ok("emip:" + client_ip(), 10, 600) or not rate_ok("emu:%d" % uid, 5, 600):
        return _too_many()
    if not mail_ready():
        return jsonify(error="Отправка писем не настроена на сервере. Обратись к администратору ZERO"), 503
    email = norm_email((request.get_json(silent=True) or {}).get("email"))
    if not email:
        return jsonify(error="Введи корректный адрес электронной почты"), 400
    cur_row = db().execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()
    if cur_row["email"] == email:
        return jsonify(error="Эта почта уже привязана к твоему аккаунту"), 400
    if db().execute("SELECT 1 FROM users WHERE email=? AND id!=?", (email, uid)).fetchone():
        return jsonify(error="Эта почта уже используется другим аккаунтом"), 409
    now = now_ts()
    old = db().execute("SELECT sent_at FROM email_codes WHERE user_id=?", (uid,)).fetchone()
    if old and now - int(old["sent_at"]) < CODE_RESEND:
        wait = CODE_RESEND - (now - int(old["sent_at"]))
        return jsonify(error="Новый код можно запросить через %d с" % wait), 429
    code = "%06d" % secrets.randbelow(1000000)
    db().execute("DELETE FROM email_codes WHERE user_id=?", (uid,))
    db().execute("INSERT INTO email_codes(user_id,email,code_hash,attempts,sent_at,expires_at) VALUES(?,?,?,0,?,?)",
                 (uid, email, _hash_code(uid, email, code), now, now + CODE_TTL))
    db().commit()
    try:
        send_mail(email, "Код подтверждения ZERO: " + code,
                  "Твой код подтверждения ZERO: %s\nОн действует 10 минут. Если это был не ты, просто проигнорируй письмо." % code,
                  _mail_html("Подтверди почту", "Введи этот код в ZERO. Он действует 10 минут.",
                             "<div style=\"font-size:34px;font-weight:700;letter-spacing:8px;color:#fff;background:#1a1a25;border-radius:12px;padding:16px;text-align:center\">%s</div>" % code,
                             "Если это был не ты, просто проигнорируй письмо."))
    except MailError as e:
        db().execute("DELETE FROM email_codes WHERE user_id=?", (uid,))
        db().commit()
        return jsonify(error=str(e)), 502
    return jsonify(ok=True, email=email, expires_in=CODE_TTL, resend_in=CODE_RESEND)


@app.post("/api/email/confirm")
@auth_required
def email_confirm_code():
    uid = g.user["id"]
    if not rate_ok("emc:%d" % uid, 10, 600):
        return _too_many()
    code = str((request.get_json(silent=True) or {}).get("code", "")).strip()
    row = db().execute("SELECT email,code_hash,attempts,expires_at FROM email_codes WHERE user_id=?", (uid,)).fetchone()
    if not row:
        return jsonify(error="Сначала запроси код подтверждения"), 400
    if int(row["expires_at"]) <= now_ts():
        db().execute("DELETE FROM email_codes WHERE user_id=?", (uid,))
        db().commit()
        return jsonify(error="Код истёк. Запроси новый"), 400
    if not (code.isdigit() and len(code) == 6) or not hmac.compare_digest(_hash_code(uid, row["email"], code), row["code_hash"]):
        attempts = int(row["attempts"]) + 1
        if attempts >= CODE_MAX_ATTEMPTS:
            db().execute("DELETE FROM email_codes WHERE user_id=?", (uid,))
            db().commit()
            return jsonify(error="Слишком много неверных попыток. Запроси новый код"), 400
        db().execute("UPDATE email_codes SET attempts=? WHERE user_id=?", (attempts, uid))
        db().commit()
        return jsonify(error="Неверный код. Осталось попыток: %d" % (CODE_MAX_ATTEMPTS - attempts)), 400
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        db().execute("UPDATE users SET email=?,email_verified_at=? WHERE id=?", (row["email"], stamp, uid))
        db().execute("DELETE FROM email_codes WHERE user_id=?", (uid,))
        db().commit()
    except DB_ERRORS:
        db().rollback()
        return jsonify(error="Эта почта уже используется другим аккаунтом"), 409
    return jsonify(ok=True, email=row["email"], verified=True)


# ---------- регистрация с подтверждением почты ----------

@app.post("/api/register/start")
def register_start():
    if not rate_ok("rgs:" + client_ip(), 5, 600):
        return _too_many()
    if not mail_ready():
        return jsonify(error="Регистрация временно недоступна: отправка писем не настроена на сервере"), 503
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    email = norm_email(data.get("email"))
    if not 3 <= len(username) <= 20 or not username.replace("_", "").isalnum():
        return jsonify(error="Имя: 3–20 символов, буквы, цифры и _"), 400
    if len(password) < 6:
        return jsonify(error="Пароль должен быть не короче 6 символов"), 400
    if len(password) > 200:
        return jsonify(error="Пароль слишком длинный"), 400
    if not email:
        return jsonify(error="Введи корректный адрес электронной почты"), 400
    if db().execute("SELECT 1 FROM users WHERE LOWER(username)=LOWER(?)", (username,)).fetchone():
        return jsonify(error="Это имя уже занято"), 409
    if db().execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        return jsonify(error="Эта почта уже используется другим аккаунтом"), 409
    now = now_ts()
    db().execute("DELETE FROM signups WHERE expires_at<?", (now - 86400,))
    old = db().execute("SELECT sent_at FROM signups WHERE email=?", (email,)).fetchone()
    if old and now - int(old["sent_at"]) < CODE_RESEND:
        return jsonify(error="Новый код можно запросить через %d с" % (CODE_RESEND - (now - int(old["sent_at"])))), 429
    code = "%06d" % secrets.randbelow(1000000)
    db().execute("DELETE FROM signups WHERE email=?", (email,))
    db().execute("INSERT INTO signups(email,username,password_hash,code_hash,attempts,sent_at,expires_at) VALUES(?,?,?,?,0,?,?)",
                 (email, username, generate_password_hash(password), _hash_code(0, email, code), now, now + CODE_TTL))
    db().commit()
    try:
        send_mail(email, "Код подтверждения ZERO: " + code,
                  "Твой код для регистрации в ZERO: %s\nОн действует 10 минут. Если это был не ты, просто проигнорируй письмо." % code,
                  _mail_html("Подтверди почту", "Введи этот код в ZERO, чтобы завершить регистрацию. Он действует 10 минут.",
                             "<div style=\"font-size:34px;font-weight:700;letter-spacing:8px;color:#fff;background:#1a1a25;border-radius:12px;padding:16px;text-align:center\">%s</div>" % code,
                             "Если это был не ты, просто проигнорируй письмо."))
    except MailError as e:
        db().execute("DELETE FROM signups WHERE email=?", (email,))
        db().commit()
        return jsonify(error=str(e)), 502
    return jsonify(ok=True, email=email, expires_in=CODE_TTL, resend_in=CODE_RESEND)


@app.post("/api/register/confirm")
def register_confirm():
    data = request.get_json(silent=True) or {}
    email = norm_email(data.get("email"))
    code = str(data.get("code", "")).strip()
    if not email:
        return jsonify(error="Введи корректный адрес электронной почты"), 400
    if not rate_ok("rgc:" + client_ip(), 15, 600) or not rate_ok("rgce:" + email, 10, 600):
        return _too_many()
    row = db().execute("SELECT username,password_hash,code_hash,attempts,expires_at FROM signups WHERE email=?", (email,)).fetchone()
    if not row:
        return jsonify(error="Сначала запроси код подтверждения"), 400
    if int(row["expires_at"]) <= now_ts():
        db().execute("DELETE FROM signups WHERE email=?", (email,))
        db().commit()
        return jsonify(error="Код истёк. Запроси новый"), 400
    if not (code.isdigit() and len(code) == 6) or not hmac.compare_digest(_hash_code(0, email, code), row["code_hash"]):
        attempts = int(row["attempts"]) + 1
        if attempts >= CODE_MAX_ATTEMPTS:
            db().execute("DELETE FROM signups WHERE email=?", (email,))
            db().commit()
            return jsonify(error="Слишком много неверных попыток. Запроси новый код"), 400
        db().execute("UPDATE signups SET attempts=? WHERE email=?", (attempts, email))
        db().commit()
        return jsonify(error="Неверный код. Осталось попыток: %d" % (CODE_MAX_ATTEMPTS - attempts)), 400
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    try:
        sql = "INSERT INTO users(username,password_hash,email,email_verified_at) VALUES(?,?,?,?)"
        args = (row["username"], row["password_hash"], email, stamp)
        if PG:
            new_id = db().execute(sql + " RETURNING id", args).fetchone()["id"]
        else:
            new_id = db().execute(sql, args).lastrowid
        db().execute("DELETE FROM signups WHERE email=?", (email,))
        token = create_session(new_id)
        db().commit()
    except DB_ERRORS:
        db().rollback()
        return jsonify(error="Это имя или почта уже заняты. Начни регистрацию заново"), 409
    return jsonify(token=token, user={"id": new_id, "username": row["username"]})


# ---------- восстановление пароля ----------

def _send_reset_async(email, link):
    """Письмо уходит в фоне, чтобы время ответа не выдавало, есть ли такая почта."""
    def run():
        try:
            send_mail(email, "Восстановление пароля ZERO",
                      "Чтобы задать новый пароль, открой ссылку (действует 30 минут, работает один раз):\n%s\n\nЕсли ты не запрашивал восстановление, проигнорируй письмо — пароль не изменится." % link,
                      _mail_html("Восстановление пароля", "Нажми кнопку, чтобы задать новый пароль. Ссылка действует 30 минут и работает один раз.",
                                 "<p style=\"text-align:center\"><a href=\"%s\" style=\"display:inline-block;background:#7c3aed;color:#fff;text-decoration:none;padding:13px 22px;border-radius:12px;font-weight:700\">Задать новый пароль</a></p>" % _html.escape(link, quote=True),
                                 "Если ты не запрашивал восстановление, проигнорируй письмо — пароль не изменится."))
        except MailError as e:
            app.logger.error("Письмо восстановления не отправлено: %s", e)
        except Exception:
            app.logger.exception("Ошибка отправки письма восстановления")
    threading.Thread(target=run, daemon=True).start()


@app.post("/api/password/forgot")
def password_forgot():
    if not rate_ok("pf:" + client_ip(), 5, 600):
        return _too_many()
    if not mail_ready(need_base=True):
        app.logger.error("Восстановление пароля недоступно: настрой SMTP и ZERO_BASE_URL")
        return jsonify(error="Восстановление пароля сейчас недоступно: почта не настроена на сервере"), 503
    email = norm_email((request.get_json(silent=True) or {}).get("email"))
    if not email:
        return jsonify(error="Введи корректный адрес электронной почты"), 400
    generic = jsonify(ok=True, message="Если эта почта привязана к аккаунту, мы отправили на неё письмо со ссылкой. Проверь «Спам»; ссылка действует 30 минут.")
    if not rate_ok("pfe:" + email, 3, 3600):
        return generic
    now = now_ts()
    db().execute("DELETE FROM password_resets WHERE expires_at<?", (now - 86400,))
    db().execute("DELETE FROM email_codes WHERE expires_at<?", (now - 86400,))
    user = db().execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    if user:
        recent = db().execute("SELECT COUNT(*) AS n FROM password_resets WHERE user_id=? AND created_at>?", (user["id"], now - 3600)).fetchone()
        if int(recent["n"]) < RESET_MAX_PER_HOUR:
            token = secrets.token_urlsafe(32)
            db().execute("UPDATE password_resets SET used_at=? WHERE user_id=? AND used_at IS NULL", (now, user["id"]))
            db().execute("INSERT INTO password_resets(user_id,token_hash,created_at,expires_at) VALUES(?,?,?,?)",
                         (user["id"], _hash_token(token), now, now + RESET_TTL))
            db().commit()
            _send_reset_async(email, mail_config()[2] + "/#reset=" + token)
        else:
            db().commit()
    else:
        db().commit()
    return generic


def _find_reset(token):
    if not isinstance(token, str) or not 20 <= len(token) <= 100:
        return None
    row = db().execute("SELECT id,user_id,expires_at,used_at FROM password_resets WHERE token_hash=?", (_hash_token(token),)).fetchone()
    if row and row["used_at"] is None and int(row["expires_at"]) > now_ts():
        return row
    return None


@app.post("/api/password/reset/check")
def password_reset_check():
    if not rate_ok("prc:" + client_ip(), 20, 600):
        return _too_many()
    if not _find_reset((request.get_json(silent=True) or {}).get("token")):
        return jsonify(error="Ссылка недействительна или устарела"), 400
    return jsonify(ok=True)


@app.post("/api/password/reset")
def password_reset():
    if not rate_ok("pr:" + client_ip(), 10, 600):
        return _too_many()
    data = request.get_json(silent=True) or {}
    password = str(data.get("password", ""))
    if len(password) < 6:
        return jsonify(error="Пароль должен быть не короче 6 символов"), 400
    if len(password) > 200:
        return jsonify(error="Пароль слишком длинный"), 400
    row = _find_reset(data.get("token"))
    if not row:
        return jsonify(error="Ссылка недействительна или устарела"), 400
    now = now_ts()
    uid = row["user_id"]
    # атомарно «забираем» ссылку: второй одновременный запрос получит rowcount 0
    claimed = db().execute("UPDATE password_resets SET used_at=? WHERE id=? AND used_at IS NULL", (now, row["id"]))
    if claimed.rowcount != 1:
        db().rollback()
        return jsonify(error="Ссылка недействительна или устарела"), 400
    db().execute("UPDATE users SET password_hash=?,token=NULL WHERE id=?", (generate_password_hash(password), uid))
    db().execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    db().execute("UPDATE password_resets SET used_at=? WHERE user_id=? AND used_at IS NULL", (now, uid))
    db().commit()
    return jsonify(ok=True)


if __name__ == "__main__":
    app.run(host="0.0.0.0",port=5000,debug=False)

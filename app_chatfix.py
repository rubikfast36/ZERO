import os
import re
import sqlite3
import secrets
import uuid
import mimetypes
import json
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, jsonify, g, send_file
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

PAGE = r"""<!doctype html>
<html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0a0a10"><title>ZERO v0.19</title>
<style>
:root{color-scheme:dark;--bg:#0a0a10;--s1:#12121a;--s2:#1a1a25;--s3:#242433;--line:#272736;--tx:#f3f3f9;--mu:#8e90a6;--v:#8b5cf6;--grad:linear-gradient(135deg,#7c3aed,#5b7cfa);--r:14px;--rl:22px}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{background:radial-gradient(900px 500px at 8% -10%,rgba(124,58,237,.24),transparent 60%),radial-gradient(700px 500px at 100% 100%,rgba(91,124,250,.13),transparent 60%),var(--bg);color:var(--tx);font:15px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;-webkit-tap-highlight-color:transparent;overflow-x:hidden}
button,input,textarea{font:inherit;color:inherit}button{cursor:pointer}
.hidden{display:none!important}.muted{color:var(--mu)}
.ic{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;flex:none}
@keyframes up{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@keyframes pop{from{opacity:0;transform:translateY(8px) scale(.96)}to{opacity:1;transform:none}}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes pulse{50%{opacity:.45}}
@keyframes slide{from{opacity:0;transform:translateX(18px)}to{opacity:1;transform:none}}
@keyframes zGlow{0%,100%{filter:drop-shadow(0 0 3px rgba(221,205,255,.35));transform:translateY(0)}50%{filter:drop-shadow(0 0 9px rgba(221,205,255,.8));transform:translateY(-1px)}}
@keyframes logoAura{0%,100%{box-shadow:0 8px 24px rgba(124,58,237,.32),0 0 0 1px rgba(190,160,255,.12)}50%{box-shadow:0 8px 28px rgba(124,58,237,.52),0 0 18px rgba(139,92,246,.25),0 0 0 1px rgba(210,190,255,.24)}}
.view-in{animation:up .4s ease both}
.logo{width:44px;height:44px;border-radius:14px;background:var(--grad);display:grid;place-items:center;color:#fff;box-shadow:0 8px 24px rgba(124,58,237,.35);flex:none}
.logo .ic{width:58%;height:58%;stroke-width:2.6}.logo{animation:logoAura 5s ease-in-out infinite}.brand-z{font-family:ui-rounded,system-ui,sans-serif;font-size:31px;font-weight:950;line-height:1;letter-spacing:-3px;color:#fff;text-shadow:0 1px 0 rgba(255,255,255,.45),0 0 12px rgba(235,220,255,.55);transform:skewX(-9deg);animation:zGlow 3.8s ease-in-out infinite}.logo.sm .brand-z{font-size:25px}.logo.lg .brand-z{font-size:49px}.logo.sm{width:36px;height:36px;border-radius:12px}.logo.lg{width:72px;height:72px;border-radius:24px;margin:0 auto}
.word{font-weight:800;letter-spacing:4px}
.btn{position:relative;border:0;border-radius:var(--r);padding:13px 18px;font-weight:600;color:#fff;background:var(--s3);transition:transform .15s,filter .2s}
.btn:active{transform:scale(.97)}.btn.primary{background:var(--grad);box-shadow:0 10px 26px rgba(124,58,237,.3)}
.btn.loading{pointer-events:none}.btn.loading span{opacity:0}.btn.loading::after{content:"";position:absolute;inset:0;margin:auto;width:18px;height:18px;border:2px solid rgba(255,255,255,.4);border-top-color:#fff;border-radius:50%;animation:spin .7s linear infinite}
.icon-btn{width:40px;height:40px;border:0;border-radius:12px;background:transparent;color:var(--mu);display:grid;place-items:center;transition:background .2s,color .2s,transform .15s}
.icon-btn:active{transform:scale(.92)}
@media(hover:hover){.btn:hover{filter:brightness(1.12)}.icon-btn:hover{background:var(--s3);color:#fff}.person:hover{background:var(--s2)}}
input,textarea{width:100%;padding:13px 14px;background:var(--s1);border:1px solid var(--line);border-radius:var(--r);outline:none;font-size:16px;transition:border-color .2s,box-shadow .2s}
textarea{resize:none;height:92px}
input:focus,textarea:focus{border-color:var(--v);box-shadow:0 0 0 3px rgba(139,92,246,.2)}
label{display:block;font-size:12px;color:var(--mu);margin:16px 0 7px}
/* auth */
.auth{min-height:100dvh;display:grid;place-items:center;padding:20px}
.auth-box{width:min(420px,100%);text-align:center}
.auth .word{font-size:26px;margin-top:14px}
.head-sw.swap{animation:up .3s ease both}
.auth h1{font-size:26px;margin:20px 0 6px}.auth p{margin:0;font-size:14px}
.card{margin-top:24px;padding:20px;text-align:left;background:rgba(26,26,37,.7);border:1px solid var(--line);border-radius:var(--rl);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
.tabs{position:relative;display:grid;grid-template-columns:1fr 1fr;background:var(--bg);border-radius:12px;padding:4px;isolation:isolate;overflow:visible}
.tab{position:relative;z-index:1;border:0;background:none;color:var(--mu);padding:10px;border-radius:9px;font-weight:600;transition:color .28s,background .28s}.tab.active{color:#fff;background:var(--grad)}
.tabs.shard-transition .tab.active{background:transparent!important;box-shadow:none!important}
#authForm #authBtn{display:block;width:min(100%,280px);margin:18px auto 0}
.tab-shard-layer{position:absolute;inset:0;z-index:4;pointer-events:none;overflow:visible;perspective:760px;transform-style:preserve-3d}
.tab-shard{position:absolute;left:var(--sx);top:var(--sy);width:var(--sw);height:var(--sh);clip-path:polygon(var(--shape));background:linear-gradient(145deg,rgba(255,255,255,.24),transparent 34%),var(--grad);border:1px solid rgba(255,255,255,.42);box-shadow:inset 0 1px 0 rgba(255,255,255,.36),inset -1px -1px 0 rgba(18,10,48,.22),0 7px 16px rgba(4,3,14,.32);filter:drop-shadow(0 3px 5px rgba(0,0,0,.28));opacity:1;transform:translate3d(0,0,0) rotateX(0) rotateY(0) rotateZ(0);transform-style:preserve-3d;backface-visibility:hidden;will-change:transform}
.tab-shard:after{content:"";position:absolute;inset:0;background:linear-gradient(135deg,rgba(255,255,255,.34),transparent 42%,rgba(12,5,35,.18));opacity:.72;pointer-events:none}
.tab-shard.fly{animation:authGlassShard 2.05s cubic-bezier(.2,.72,.2,1) both}
@keyframes authGlassShard{
  0%{opacity:1;transform:translate3d(0,0,0) rotateX(0) rotateY(0) rotateZ(0) scale(1);filter:brightness(1) drop-shadow(0 1px 2px rgba(0,0,0,.18))}
  16%{opacity:1;transform:translate3d(var(--liftx),var(--lifty),var(--liftz)) rotateX(var(--rx)) rotateY(var(--ry)) rotateZ(var(--tilt)) scale(1.04);filter:brightness(1.5) drop-shadow(0 22px 18px rgba(0,0,0,.42))}
  30%{opacity:1;transform:translate3d(calc(var(--dx)*.18 + var(--liftx)),calc(var(--dy)*.18 + var(--lifty)),var(--liftz)) rotateX(var(--rx)) rotateY(var(--ry)) rotateZ(var(--tilt)) scale(1.02);filter:brightness(1.32) drop-shadow(0 20px 16px rgba(0,0,0,.38))}
  78%{opacity:1;transform:translate3d(calc(var(--dx) + var(--liftx)*.72),calc(var(--dy) + var(--lifty)*.72),calc(var(--liftz)*.72)) rotateX(calc(var(--rx)*.72)) rotateY(calc(var(--ry)*.72)) rotateZ(calc(var(--tilt)*.72)) scale(1.01);filter:brightness(1.2) drop-shadow(0 16px 13px rgba(0,0,0,.32))}
  90%{opacity:1;transform:translate3d(var(--dx),var(--dy),0) rotateX(0) rotateY(0) rotateZ(0) scale(1);filter:brightness(1.08) drop-shadow(0 7px 7px rgba(0,0,0,.2))}
  100%{opacity:1;transform:translate3d(var(--dx),var(--dy),0) rotateX(0) rotateY(0) rotateZ(0) scale(1);filter:brightness(1) drop-shadow(0 1px 2px rgba(0,0,0,.12))}
}
@media(prefers-reduced-motion:reduce){.tab-shard.fly{animation:none!important;display:none!important}}
/* tabs */
.ptabs{display:grid;grid-template-columns:1fr 1fr;gap:4px;margin:10px 14px 4px;background:var(--bg);border-radius:12px;padding:4px}
.ptab{border:0;background:none;color:var(--mu);padding:9px;border-radius:9px;font-weight:600;transition:color .2s,background .2s}.ptab.active{background:var(--grad);color:#fff}
/* shell */
.shell{height:100dvh;display:grid;grid-template-columns:330px 1fr;max-width:1320px;margin:auto}
.side{display:flex;flex-direction:column;min-height:0;background:var(--s1);border-right:1px solid var(--line)}
.side-top{display:flex;align-items:center;gap:12px;padding:16px 16px 8px}.side-top .word{font-size:18px}
.search{position:relative;margin:8px 14px}.search .ic{position:absolute;left:13px;top:50%;margin-top:-10px;color:var(--mu)}.search input{padding-left:42px;background:var(--bg)}
.cap{font-size:11px;letter-spacing:1.5px;color:var(--mu);margin:12px 20px 6px;text-transform:uppercase}
.users{flex:1;overflow:auto;padding:0 10px;overscroll-behavior:contain}
.person{width:100%;display:flex;align-items:center;gap:12px;padding:10px;border:0;border-radius:var(--r);background:none;text-align:left;margin-bottom:2px;transition:background .2s,transform .15s}
.person:active{transform:scale(.98)}.person.active{background:linear-gradient(110deg,rgba(124,58,237,.35),rgba(91,124,250,.2))}
.pt{min-width:0}.pt b,.pt span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pt b{font-size:15px}.pt span{font-size:12.5px;color:var(--mu)}
.av{width:44px;height:44px;border-radius:15px;display:grid;place-items:center;font-weight:700;font-size:18px;color:#fff;flex:none;background:var(--s3)}
.av.xl{width:104px;height:104px;border-radius:34px;font-size:44px;border:4px solid var(--s2);margin:-52px auto 0;position:relative;box-shadow:0 10px 30px rgba(0,0,0,.4)}
.me{display:flex;align-items:center;gap:6px;padding:10px;border-top:1px solid var(--line);padding-bottom:max(10px,env(safe-area-inset-bottom))}
.version{font-size:10px;letter-spacing:.6px;color:var(--mu);text-align:center;padding:4px 8px 8px;opacity:.75}
.saved-card{border:1px solid rgba(139,92,246,.35);background:linear-gradient(135deg,rgba(124,58,237,.18),rgba(91,124,250,.10));border-radius:18px;padding:18px;max-width:420px;margin:0 auto}
.saved-card .saved-icon{width:62px;height:62px;border-radius:20px;margin:0 auto 12px;display:grid;place-items:center;background:var(--grad);color:white;font-size:26px;box-shadow:0 8px 26px rgba(124,58,237,.32)}
.saved-shape{display:block;width:27px;height:27px;background:linear-gradient(145deg,#fff,#d9ccff);clip-path:polygon(50% 0%,61% 35%,98% 35%,68% 57%,79% 91%,50% 70%,21% 91%,32% 57%,2% 35%,39% 35%);filter:drop-shadow(0 0 7px rgba(255,255,255,.55));animation:savedMorph 8s cubic-bezier(.45,0,.25,1) infinite,savedTurn 16s linear infinite}
.saved-avatar{background:var(--grad)!important;overflow:hidden}
.saved-avatar .saved-shape{width:22px;height:22px}
@keyframes savedMorph{0%,100%{clip-path:polygon(50% 0%,61% 35%,98% 35%,68% 57%,79% 91%,50% 70%,21% 91%,32% 57%,2% 35%,39% 35%);border-radius:0}25%{clip-path:polygon(20% 5%,50% 5%,80% 5%,95% 20%,95% 50%,95% 80%,80% 95%,50% 95%,20% 95%,5% 50%);border-radius:4px}50%{clip-path:polygon(50% 2%,79% 10%,95% 31%,95% 69%,79% 90%,50% 98%,21% 90%,5% 69%,5% 31%,21% 10%);border-radius:50%}75%{clip-path:polygon(50% 0%,70% 30%,100% 50%,70% 70%,50% 100%,30% 70%,0% 50%,30% 30%,50% 0%,50% 0%);border-radius:3px}}
@keyframes savedTurn{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.saved-shape{animation:none}}
.saved-card h3{margin:0 0 6px;font-size:20px}
.saved-card p{color:var(--mu);margin:0 0 14px;font-size:14px}
.saved-open{border:0;border-radius:12px;padding:11px 16px;color:#fff;background:var(--grad);font-weight:700}
.me-btn{flex:1;min-width:0;display:flex;align-items:center;gap:12px;border:0;background:none;text-align:left;padding:6px;border-radius:var(--r)}
.me-btn .av{width:40px;height:40px;font-size:16px;border-radius:13px}
.note{text-align:center;color:var(--mu);padding:32px 18px;font-size:13px;animation:up .3s ease both}.note b{display:block;color:var(--tx);font-size:15px;margin:10px 0 4px}.note span{display:block}.note .ic{width:36px;height:36px;color:var(--v)}
.sk{animation:pulse 1.3s ease-in-out infinite}.sk .av{background:var(--s3)}.sk .lines{flex:1}.sk i{display:block;height:11px;border-radius:6px;background:var(--s3);margin:6px 0;width:70%}.sk i+i{width:45%}
.main{min-width:0;min-height:0;display:flex;flex-direction:column;background:rgba(13,13,20,.6)}
.empty{margin:auto;text-align:center;padding:20px;animation:up .4s ease both}.empty h3{margin:18px 0 6px;font-size:20px}.empty .logo{opacity:.9}
.dialog{flex:1;min-height:0;display:flex;flex-direction:column}.dialog.in{animation:slide .25s ease both}
.dhead{display:flex;align-items:center;gap:6px;padding:10px 14px;border-bottom:1px solid var(--line);background:var(--s1)}
.back{display:none}.peer{flex:1;min-width:0;display:flex;align-items:center;gap:12px;border:0;background:none;text-align:left;padding:4px;border-radius:var(--r)}
.peer b,.peer span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.peer span{font-size:12.5px;color:var(--mu)}


.voice-player{display:flex;align-items:center;gap:10px;width:min(330px,74vw);padding:10px 11px;border-radius:16px;background:rgba(0,0,0,.16);min-width:220px}
.voice-play{width:38px;height:38px;border:0;border-radius:50%;background:var(--grad);color:#fff;display:grid;place-items:center;flex:none;font-size:15px}
.voice-player-main{flex:1;min-width:0}
.voice-player-wave{height:30px;display:flex;align-items:center;gap:2px;overflow:hidden}
.voice-player-wave i{display:block;flex:1;min-width:2px;border-radius:5px;background:rgba(255,255,255,.55);height:5px}
.voice-player-wave i.played{background:#fff}
.voice-player-meta{display:flex;justify-content:space-between;gap:8px;font-size:10px;color:rgba(255,255,255,.78);font-variant-numeric:tabular-nums}
.voice-download{border:0;background:transparent;color:inherit;opacity:.8;padding:5px;font-size:17px}
.media-preview{cursor:zoom-in;transition:filter .2s}.media-preview:active{filter:brightness(.85)}
.image-viewer{position:fixed;inset:0;z-index:90;background:rgba(0,0,0,.96);display:flex;flex-direction:column;align-items:center;justify-content:center;padding:56px 12px 18px;animation:fade .16s ease both}
.image-viewer img{max-width:100%;max-height:calc(100dvh - 100px);object-fit:contain;transition:transform .2s;touch-action:pan-x pan-y}
.image-viewer.zoomed img{transform:scale(1.8);cursor:zoom-out}
.image-viewer-tools{position:absolute;top:calc(env(safe-area-inset-top,0px) + 10px);right:12px;left:12px;display:flex;justify-content:space-between;align-items:center}
.image-viewer-tools button{border:0;border-radius:12px;background:rgba(255,255,255,.13);color:#fff;padding:10px 13px;font-size:17px}
.image-viewer-caption{position:absolute;bottom:calc(env(safe-area-inset-bottom,0px) + 12px);color:#ddd;font-size:12px}
.voice-meter .voice-wave{justify-content:flex-start;gap:2px}
.voice-meter .voice-wave i{flex:0 0 3px;width:3px;transition:height .07s linear}
@media(max-width:420px){.voice-player{min-width:0;width:min(300px,72vw);gap:8px}.voice-player-wave{height:26px}}
.media-tools{display:flex;align-items:center;gap:8px}.file-btn{width:42px;height:42px;border:0;border-radius:12px;background:var(--s2);color:var(--mu);display:grid;place-items:center;flex:none}.file-btn:hover{color:#fff;background:var(--s3)}.media-preview{display:block;max-width:min(340px,72vw);max-height:360px;border-radius:12px;object-fit:contain;margin:3px 0}.media-video{max-width:min(340px,72vw);max-height:360px;border-radius:12px;display:block;margin:3px 0}.audio-player{display:block;width:min(320px,70vw);height:42px;margin:4px 0;accent-color:#a78bfa}.file-card{display:flex;gap:10px;align-items:center;padding:10px 12px;border-radius:12px;background:rgba(0,0,0,.14);min-width:170px;max-width:320px}.file-card a{color:inherit;text-decoration:none;overflow-wrap:anywhere}.file-meta{font-size:12px;color:var(--mu)}.uploading{opacity:.7}
.messages{flex:1;min-height:0;overflow:auto;padding:16px;display:flex;flex-direction:column;gap:8px;overscroll-behavior:contain;position:relative;isolation:isolate}
.messages{overflow-x:hidden;scrollbar-width:thin;scrollbar-color:rgba(160,135,220,.42) transparent}
.messages::-webkit-scrollbar{width:5px;height:0}
.messages::-webkit-scrollbar:horizontal{display:none}
.messages>*{max-width:100%;min-width:0}
.chat-date-float{position:sticky;top:8px;z-index:8;align-self:center;display:flex;justify-content:center;margin:0 auto 2px;pointer-events:auto}
.chat-date-trigger{display:flex;align-items:center;gap:8px;padding:7px 12px;border:1px solid color-mix(in srgb,var(--z-line,#777) 55%,transparent);border-radius:999px;background:color-mix(in srgb,var(--s2) 84%,transparent);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);color:var(--tx);font-size:11px;font-weight:700;letter-spacing:.2px;box-shadow:0 5px 18px rgba(0,0,0,.18)}
.chat-date-trigger .date-caret{font-size:9px;opacity:.65;transition:transform .2s}
.chat-date-float.open .date-caret{transform:rotate(180deg)}
.chat-date-menu{position:absolute;top:calc(100% + 7px);left:50%;transform:translateX(-50%);width:min(230px,72vw);max-height: min(45dvh,300px);overflow:auto;padding:6px;border:1px solid var(--line);border-radius:16px;background:color-mix(in srgb,var(--s2) 96%,transparent);backdrop-filter:blur(20px);box-shadow:0 16px 42px rgba(0,0,0,.38)}
.chat-date-menu button{display:flex;justify-content:space-between;align-items:center;width:100%;padding:10px 11px;border:0;border-radius:10px;background:transparent;color:var(--tx);font-size:12px;text-align:left}
.chat-date-menu button:active,.chat-date-menu button.active{background:color-mix(in srgb,var(--v) 20%,transparent)}
.chat-date-menu button small{color:var(--mu);font-size:10px}
.chat-day-divider{align-self:center;display:flex;align-items:center;gap:9px;max-width:100%;margin:12px 0 7px;padding:6px 12px;border:1px solid color-mix(in srgb,var(--z-line,#777) 38%,transparent);border-radius:999px;background:color-mix(in srgb,var(--s2) 76%,transparent);color:var(--mu);font-size:10px;font-weight:700;letter-spacing:.25px;box-shadow:0 3px 12px rgba(0,0,0,.12)}
.chat-day-divider:before,.chat-day-divider:after{content:"";width:13px;height:1px;background:currentColor;opacity:.3}

.msg{max-width:min(78%,540px);padding:10px 14px 8px;border-radius:19px 19px 19px 7px;background:var(--s3);align-self:flex-start;overflow-wrap:anywhere;box-shadow:0 2px 9px rgba(0,0,0,.09);position:relative;transition:transform .16s ease,filter .16s ease;touch-action:pan-y;user-select:text;-webkit-user-select:text}.msg.mine{box-shadow:0 3px 12px rgba(76,45,145,.16)}.msg.swipe-hint{filter:brightness(1.08)}.msg.swipe-done{animation:replyNudge .24s ease}@keyframes replyNudge{50%{transform:translateX(7px)}}.msg-reply{display:block;border-left:3px solid #b69aff;background:rgba(0,0,0,.13);border-radius:8px;padding:6px 9px;margin:0 0 7px;font-size:12px;line-height:1.35;max-width:100%;overflow:hidden}.msg.mine .msg-reply{border-left-color:rgba(255,255,255,.9);background:rgba(0,0,0,.13)}.msg-reply b{display:block;font-size:11px;margin-bottom:2px;opacity:.95}.msg-reply span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:.82}.reply-bar{display:flex;align-items:center;gap:10px;padding:8px 14px;background:var(--s1);border-top:1px solid var(--line);animation:up .16s ease}.reply-bar.hidden{display:none}.reply-bar-mark{width:3px;align-self:stretch;border-radius:4px;background:var(--v)}.reply-bar-copy{flex:1;min-width:0}.reply-bar-copy b,.reply-bar-copy span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.reply-bar-copy b{font-size:12px;color:var(--v)}.reply-bar-copy span{font-size:12px;color:var(--mu);margin-top:2px}.reply-bar button{border:0;background:var(--s3);color:var(--mu);width:30px;height:30px;border-radius:50%;font-size:20px;line-height:1}
.msg.mine{align-self:flex-end;background:var(--grad);border-radius:18px 18px 6px 18px}.msg.new{animation:pop .25s ease both}
.msg .t{white-space:pre-wrap}.msg .tm{font-size:10.5px;opacity:.72;text-align:right;margin-top:3px}.msg .receipt{margin-left:4px;font-weight:700;letter-spacing:-1px}.msg .receipt.read{color:var(--receipt-read-color,#c6a8ff);opacity:1}.msg.pending{opacity:.78}.msg.failed{opacity:1;border:1px solid #ef6675}.msg .retry{background:transparent;border:0;color:#ff8792;text-decoration:underline;font:inherit;cursor:pointer;margin-left:4px}
.sk-msg{height:38px;width:55%;border-radius:18px;background:var(--s3);animation:pulse 1.3s ease-in-out infinite}.sk-msg.b{align-self:flex-end;width:40%}
.voice-meter{display:none;align-items:center;gap:12px;padding:10px 14px 8px;background:var(--s1);border-top:1px solid var(--line);min-height:58px}.voice-meter.active{display:flex;animation:up .18s ease both}.voice-live{display:flex;align-items:center;gap:7px;white-space:nowrap;font-size:12px;font-weight:700;color:#ff8792}.voice-live-dot{width:8px;height:8px;border-radius:50%;background:#ff6577;box-shadow:0 0 10px rgba(255,101,119,.75);animation:recordPulse .9s ease-in-out infinite}.voice-wave{height:34px;min-width:0;flex:1;display:flex;align-items:center;justify-content:center;gap:3px;overflow:hidden}.voice-wave i{display:block;width:3px;height:5px;min-height:4px;border-radius:4px;background:linear-gradient(180deg,#bca4ff,#7950e8);opacity:.95;transition:height .08s linear}.voice-time{font-size:12px;font-variant-numeric:tabular-nums;color:var(--tx);min-width:38px;text-align:right}.voice-meter-hint{font-size:10px;color:var(--mu);white-space:nowrap}@media(max-width:420px){.voice-meter{gap:8px;padding-inline:10px}.voice-meter-hint{display:none}.voice-wave{gap:2px}.voice-wave i{width:2px}}
.send{display:flex;flex-wrap:nowrap;align-items:center;gap:8px;width:100%;min-width:0;padding:10px 12px;padding-bottom:max(10px,env(safe-area-inset-bottom));border-top:1px solid var(--line);background:var(--s1);box-sizing:border-box}
.send #message{display:block;flex:1 1 0%;width:0;min-width:0;max-width:100%;height:52px;margin:0;border-radius:26px;padding:12px 14px;box-sizing:border-box}
.send #fileBtn,.send #voiceBtn,.send #sendBtn{flex:0 0 auto;min-width:0}
@media(max-width:360px){.send{gap:6px;padding-left:8px;padding-right:8px}.send #message{padding-left:10px;padding-right:10px;font-size:14px}}
.send-btn{width:46px;height:46px;border:0;border-radius:50%;background:var(--grad);color:#fff;display:grid;place-items:center;flex:none;transition:transform .15s}
.send-btn:active{transform:scale(.9)}.send-btn.pop{animation:pop .25s ease}.voice-btn{width:44px;height:44px;border:1px solid var(--line);border-radius:50%;background:var(--s2);color:var(--mu);display:grid;place-items:center;flex:none;transition:all .2s}.voice-btn.recording{background:rgba(239,68,68,.18);border-color:#ef6675;color:#ff8792;animation:recordPulse 1.2s ease-in-out infinite}@keyframes recordPulse{50%{box-shadow:0 0 0 7px rgba(239,68,68,.08)}}.voice-btn:disabled{opacity:.45}
/* profile */
.sheet{position:fixed;inset:0;z-index:20;display:grid;place-items:center;padding:16px}
.sheet-bg{position:absolute;inset:0;background:rgba(0,0,0,.6);animation:fade .2s ease both}@keyframes fade{from{opacity:0}}
.panel{position:relative;width:min(560px,100%);max-height:94dvh;overflow:auto;background:var(--s2);border:1px solid var(--line);border-radius:26px;animation:pop .28s ease both;padding-bottom:20px}
.banner{height:110px;background:var(--grad)}.x{position:absolute;top:10px;right:10px;background:rgba(0,0,0,.3);color:#fff;z-index:2}
.pbody{text-align:center;padding:0 20px}.pbody h2{margin:14px 0 2px;font-size:22px}
.pill{display:inline-block;margin-top:12px;padding:6px 14px;border-radius:99px;background:rgba(139,92,246,.18);color:#d2c3ff;font-size:13px}.pill.dim{background:var(--s3);color:var(--mu)}
.pcard{margin:18px 0;text-align:left;background:var(--s1);border:1px solid var(--line);border-radius:var(--r);padding:4px 16px}
.row{padding:12px 0;border-bottom:1px solid var(--line)}.row:last-child{border:0}.row small{display:block;color:var(--mu);font-size:11px;letter-spacing:1px;text-transform:uppercase;margin-bottom:4px}.row div{white-space:pre-wrap;overflow-wrap:anywhere}
.pbody .btn{width:100%}.pform{padding:0 20px}.pform .acts{display:flex;gap:10px;margin-top:20px}.pform .acts .btn{flex:1}
.profile-hero{position:relative;text-align:center;padding:0 20px 4px}.profile-cover{height:142px;margin:-1px -1px 0;background:radial-gradient(ellipse at 18% 0%,rgba(255,255,255,.24),transparent 40%),linear-gradient(125deg,#37206b 0%,#6743b7 48%,#263d78 100%);position:relative;overflow:hidden}.profile-cover:after{content:"";position:absolute;width:220px;height:220px;border:1px solid rgba(255,255,255,.12);border-radius:50%;right:-42px;top:-112px;box-shadow:0 0 0 24px rgba(255,255,255,.035),0 0 0 50px rgba(255,255,255,.025)}.profile-avatar-wrap{width:92px;height:92px;margin:-48px auto 10px;position:relative;border:5px solid var(--s2);border-radius:28px;background:var(--s2)}.profile-avatar-wrap .av{width:100%;height:100%;border-radius:23px;font-size:30px}.profile-hero h2{margin:8px 0 2px}.presence-chip{display:inline-flex;align-items:center;gap:7px;margin:10px 0 0;padding:7px 12px;border:1px solid var(--line);border-radius:99px;background:var(--s1);font-size:13px}.presence-dot{width:8px;height:8px;border-radius:50%;background:#85859a;box-shadow:0 0 9px currentColor}.presence-dot.online{background:#5ce0a0;color:#5ce0a0}.presence-dot.offline{background:#85859a;color:#85859a}.profile-section-title{font-size:11px;letter-spacing:1.2px;text-transform:uppercase;color:var(--mu);margin:18px 0 8px}.status-preview{display:flex;align-items:center;gap:9px;padding:11px 12px;background:var(--s1);border:1px solid var(--line);border-radius:13px;margin:8px 0}.status-preview b{font-size:13px}.status-preview small{display:block;color:var(--mu);font-size:11px}.color-input{height:44px;padding:5px;background:var(--s1);width:64px}.toggle-row{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}.toggle-row input{width:20px;height:20px;accent-color:var(--v)}.pform .hint{font-size:11px;color:var(--mu);margin-top:5px;line-height:1.4}
.toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom));transform:translate(-50%,12px);background:var(--s3);border:1px solid var(--line);padding:11px 18px;border-radius:14px;opacity:0;pointer-events:none;transition:.25s;z-index:30;max-width:90vw;text-align:center}
.toast.show{opacity:1;transform:translate(-50%,0)}
/* ZERO in-app action sheet */
.action-overlay{position:fixed;inset:0;z-index:60;display:grid;place-items:center;padding:18px;background:rgba(0,0,0,.62);backdrop-filter:blur(5px);-webkit-backdrop-filter:blur(5px);animation:fade .16s ease both}
.action-panel{width:min(390px,100%);max-height:min(82dvh,620px);overflow:auto;background:var(--s2);border:1px solid var(--line);border-radius:22px;padding:18px;box-shadow:0 24px 80px rgba(0,0,0,.48);animation:pop .18s ease both}
.action-title{font-size:16px;font-weight:750;margin:0 36px 5px 0}
.action-subtitle{font-size:12px;color:var(--mu);margin:0 0 14px;overflow-wrap:anywhere}
.action-list{display:grid;gap:5px}
.action-item{display:flex;align-items:center;gap:12px;width:100%;min-height:48px;padding:11px 12px;border:0;border-radius:13px;background:transparent;color:var(--tx);text-align:left;font-weight:600}
.action-item:active{background:var(--s3)}
.action-item .ic{color:var(--mu)}
.action-item.danger{color:#ff8792}
.action-item.danger .ic{color:#ff8792}
.action-separator{height:1px;background:var(--line);margin:6px 0}
.action-close{position:absolute;right:18px;top:15px}
.action-head{position:relative}
.action-textarea{min-height:110px;margin:12px 0 4px}
.action-buttons{display:flex;gap:9px;margin-top:14px}
.action-buttons .btn{flex:1}
.action-message{padding:10px 12px;border-radius:12px;background:var(--s1);border:1px solid var(--line);font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:100px;overflow:auto}
@media(max-width:700px){
 .action-overlay{align-items:end;padding:0}
 .action-panel{width:100%;max-height:84dvh;border-radius:24px 24px 0 0;padding:20px 18px max(22px,env(safe-area-inset-bottom));border-bottom:0}
 .action-item{min-height:52px}
}

@media(max-width:700px){
.shell{grid-template-columns:1fr}.main{display:none}.shell.chat-open .side{display:none}.shell.chat-open .main{display:flex}
.back{display:grid}.msg{max-width:85%}.sheet{place-items:end center;padding:0}.panel{border-radius:26px 26px 0 0;width:100%}
}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
/* ZERO Theme Studio v0.8 */
.dialog{background:var(--th-chatbg,transparent)}
.messages>.msg,.messages>.note{position:relative;z-index:1}.messages .msg{background:var(--th-other,var(--s3));color:var(--th-mtx,inherit)}
.messages .msg.mine{background:var(--th-mine,var(--grad))}
.th-panel{padding:16px 16px 22px}
.th-top{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;font-size:17px}
.th-tabs{display:flex;gap:6px;margin:6px 0}
.th-tab{flex:1;border:1px solid var(--line);background:var(--s1);color:var(--mu);border-radius:12px;padding:9px 6px;font-weight:600}
.th-tab.on{background:var(--grad);color:#fff;border-color:transparent}
.dhead,.send,.voice-meter{background:var(--th-bar,var(--s1))}
.side{background:var(--th-side,var(--s1))}
.th-pw{display:flex;height:240px;overflow:hidden;border:1px solid var(--line);border-radius:16px;margin:10px 0}
.th-fs{flex:0 0 52px;background:var(--th-side,var(--s1));border-right:1px solid var(--line)}
.th-pc{flex:1;min-width:0;display:flex;flex-direction:column}
.th-fh,.th-fi{flex:none;padding:9px 12px;background:var(--th-bar,var(--s1));font-size:13px;color:var(--mu)}
.th-fh{border-bottom:1px solid var(--line);color:var(--tx);font-weight:600}
.th-fi{border-top:1px solid var(--line)}
.th-prev{flex:1;min-height:0;overflow:hidden}
.th-row input[type=checkbox]{flex:none;width:22px;height:22px;margin-right:auto;padding:0}
.th-row{display:flex;align-items:center;gap:8px;margin:8px 0}
.th-row label{flex:0 0 40%;font-size:13px;color:var(--mu);margin:0}
.th-row input,.th-row select{flex:1;width:auto;min-width:0;padding:4px 8px}
.th-row input[type=color]{height:36px;padding:2px}
.th-row select{background:var(--s1);color:var(--tx);border:1px solid var(--line);border-radius:10px;padding:9px;font-size:14px}
.th-file{flex:1}
.th-reset{width:32px;height:32px;flex:none}
.th-acts{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}
.th-acts .btn{flex:1 1 40%;width:auto}
.th-sub{margin:14px 0 4px;font-size:13px;color:var(--mu)}
.th-list .it{display:flex;align-items:center;gap:6px;padding:8px 0;border-top:1px solid var(--line)}
.th-list .it span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.th-list .btn{width:auto;padding:7px 10px;font-size:12px}
.th-list label{display:flex;gap:10px;align-items:center;padding:8px 0}
.th-list input[type=checkbox]{width:auto;padding:0}


/* ZERO v0.15 — media cards and stable message alignment */
.messages{align-items:stretch;gap:10px;padding:14px 12px 18px}
.messages .msg{flex:0 0 auto;width:fit-content;min-width:0;max-width:min(82%,520px);margin:0;translate:none!important}
.messages .msg:not(.mine){align-self:flex-start!important;margin-left:0!important;margin-right:auto!important;border-radius:19px 19px 19px 7px}
.messages .msg.mine{align-self:flex-end!important;margin-left:auto!important;margin-right:0!important;border-radius:19px 19px 7px 19px}
.messages[data-align=left] .msg.mine{align-self:flex-end!important;border-radius:19px 19px 7px 19px}
.messages[data-align=center] .msg:not(.mine){align-self:flex-start!important}.messages[data-align=center] .msg.mine{align-self:flex-end!important}
.msg:has(.voice-player),.msg:has(.media-preview),.msg:has(.media-error){padding:7px;max-width:min(86%,390px)}
.voice-player{width:100%;max-width:360px;min-width:0;gap:11px;padding:12px;border:1px solid rgba(255,255,255,.12);border-radius:17px;background:linear-gradient(135deg,rgba(18,12,42,.34),rgba(22,31,76,.28));box-shadow:inset 0 1px 0 rgba(255,255,255,.08)}
.voice-play{width:44px;height:44px;border:1px solid rgba(255,255,255,.2);box-shadow:0 4px 14px rgba(0,0,0,.18);font-size:16px}
.voice-player-main{flex:1 1 auto;min-width:0}
.voice-player-wave{height:34px;gap:2px;cursor:pointer;padding:0 1px}
.voice-player-wave i{min-width:2px;max-height:27px;border-radius:4px;background:rgba(255,255,255,.48)}
.voice-player-wave i.played{background:#fff;box-shadow:0 0 5px rgba(255,255,255,.25)}
.voice-player-meta{font-size:11px;font-weight:600;letter-spacing:.1px;color:rgba(255,255,255,.82);margin-top:3px}
.voice-download{width:32px;height:32px;border-radius:10px;background:rgba(255,255,255,.08);font-size:17px;flex:none}
.media-preview{display:block;width:auto;max-width:100%;max-height:420px;min-width:0;height:auto;object-fit:contain;background:rgba(0,0,0,.12);border-radius:14px;margin:0 auto}
.msg:has(.media-preview){width:fit-content;max-width:min(88%,390px)}
.media-error{display:flex;align-items:center;gap:10px;min-width:180px;max-width:320px;padding:13px;border-radius:13px;background:rgba(0,0,0,.16);font-size:13px;color:rgba(255,255,255,.86)}
.media-error-icon{width:36px;height:36px;display:grid;place-items:center;flex:none;border-radius:11px;background:rgba(255,255,255,.12);font-size:19px}
.media-error button{margin-left:auto;border:0;border-radius:9px;padding:7px 9px;background:rgba(255,255,255,.14);color:inherit;font-size:12px}
.msg .tm{padding:1px 4px 0;font-size:10.5px}
@media(max-width:420px){.messages{padding:12px 10px 16px}.messages .msg{max-width:86%}.msg:has(.voice-player){max-width:90%}.voice-player{gap:9px;padding:10px}.voice-play{width:40px;height:40px}.media-preview{max-height:380px}}


/* ZERO message deletion: expand, snap-shrink, then leave drifting particles */
.msg.deleting{z-index:5;transform-origin:center;animation:zeroMessageDelete .78s cubic-bezier(.2,.75,.22,1) forwards!important;pointer-events:none}
@keyframes zeroMessageDelete{
  0%{opacity:1;transform:scale(1);filter:brightness(1)}
  34%{opacity:1;transform:scale(1.13);filter:brightness(1.22)}
  56%{opacity:1;transform:scale(1.13);filter:brightness(1.22)}
  76%{opacity:.9;transform:scale(1.04);filter:brightness(1.12)}
  100%{opacity:0;transform:scale(.025);filter:brightness(1.7)}
}
.messages>.zero-particles{position:absolute;left:0;top:0;width:100%;height:0;z-index:0;pointer-events:none;overflow:hidden}
.zero-particle-group{position:absolute;inset:0;pointer-events:none;will-change:transform,opacity}
.zero-particle-group.leaving{animation:zeroGroupLeave 1.15s cubic-bezier(.35,.05,.4,1) forwards}
@keyframes zeroGroupLeave{
  0%{transform:translate3d(0,0,0);opacity:1}
  100%{transform:translate3d(0,-120px,0);opacity:0}
}
.zero-particle{position:absolute;left:var(--px);top:var(--py);width:var(--sz);height:var(--sz);border-radius:var(--round);background:var(--pc);box-shadow:0 0 8px var(--pc),0 0 18px color-mix(in srgb,var(--pc),transparent 35%);opacity:.88;translate:0 0;animation:zeroParticleBurst 2.2s cubic-bezier(.1,.6,.2,1) forwards,zeroParticleFloat var(--float) ease-in-out 2.2s infinite alternate;will-change:translate,transform}
@keyframes zeroParticleBurst{
  0%{translate:0 0;opacity:0;scale:.2}
  18%{opacity:1;scale:1.15}
  100%{translate:var(--dx) var(--dy);opacity:.88;scale:1}
}
@keyframes zeroParticleFloat{
  0%{transform:translate3d(0,0,0) rotate(0deg);filter:brightness(1)}
  50%{transform:translate3d(var(--sway),-13px,0) rotate(35deg);filter:brightness(1.3)}
  100%{transform:translate3d(0,7px,0) rotate(70deg);filter:brightness(.9)}
}


/* ZERO neon: только оформление. Цвета Theme Studio (--th-*) сохраняются, свечение лежит поверх */
:root{--neon:#a67bff}
body{background:radial-gradient(900px 520px at 6% -12%,rgba(139,92,246,.34),transparent 60%),radial-gradient(760px 520px at 100% 105%,rgba(80,120,255,.2),transparent 60%),var(--bg)}
.side{border-right:1px solid rgba(166,123,255,.22);box-shadow:1px 0 22px rgba(139,92,246,.1)}
.dhead{border-bottom:1px solid rgba(166,123,255,.3);box-shadow:0 1px 18px rgba(139,92,246,.18)}
.side-top .word{text-shadow:0 0 12px rgba(190,160,255,.75)}
.av{box-shadow:0 0 0 1px rgba(190,160,255,.28),0 0 12px rgba(139,92,246,.32)}
.person{padding:9px;border:1px solid transparent;transition:background .2s,transform .15s,border-color .2s,box-shadow .25s}
.person.active{border-color:rgba(166,123,255,.55);box-shadow:0 0 16px rgba(139,92,246,.3),inset 0 0 14px rgba(139,92,246,.15)}
@media(hover:hover){.person:hover{background:rgba(139,92,246,.12);border-color:rgba(166,123,255,.3);transform:translateX(2px)}.icon-btn:hover{box-shadow:0 0 14px rgba(139,92,246,.45)}}
.messages .msg{border:1px solid rgba(166,123,255,.22);box-shadow:0 0 12px rgba(139,92,246,.15),0 2px 9px rgba(0,0,0,.2)}
.messages .msg.mine{border-color:rgba(205,185,255,.4);box-shadow:0 0 18px rgba(139,92,246,.45),0 0 2px rgba(225,210,255,.5),0 3px 12px rgba(76,45,145,.3)}
.messages .msg.failed{border-color:#ef6675;box-shadow:0 0 12px rgba(239,102,117,.38)}
.messages .msg.new{animation:neonIn .45s cubic-bezier(.2,.8,.25,1) backwards}
@keyframes neonIn{0%{opacity:0;transform:translateY(12px) scale(.94);filter:brightness(1.6)}60%{opacity:1;filter:brightness(1.25)}100%{opacity:1;transform:none;filter:none}}
.send{border-top:1px solid rgba(166,123,255,.3);box-shadow:0 -1px 18px rgba(139,92,246,.16)}
.send #message{background:rgba(10,10,18,.78);border:1px solid rgba(166,123,255,.32)}
.send #message:focus{border-color:var(--neon);box-shadow:0 0 0 1px rgba(166,123,255,.55),0 0 18px rgba(139,92,246,.45)}
.send-btn{box-shadow:0 0 16px rgba(139,92,246,.6);animation:neonBreath 3.2s ease-in-out infinite;transition:transform .15s,box-shadow .2s}
@keyframes neonBreath{0%,100%{box-shadow:0 0 12px rgba(139,92,246,.5)}50%{box-shadow:0 0 24px rgba(139,92,246,.9),0 0 4px rgba(220,205,255,.5)}}
.voice-btn,.file-btn{transition:all .2s}
@media(hover:hover){.send-btn:hover{box-shadow:0 0 28px rgba(139,92,246,.95)}.voice-btn:hover,.file-btn:hover{border-color:var(--neon);color:#fff;box-shadow:0 0 14px rgba(139,92,246,.5)}}
.btn.primary{box-shadow:0 0 20px rgba(139,92,246,.5),0 10px 26px rgba(124,58,237,.3)}
.ptab.active,.th-tab.on{box-shadow:0 0 16px rgba(139,92,246,.5)}
input:focus,textarea:focus{border-color:var(--neon);box-shadow:0 0 0 1px rgba(166,123,255,.5),0 0 16px rgba(139,92,246,.35)}
.toast,.panel{border:1px solid rgba(166,123,255,.35);box-shadow:0 0 26px rgba(139,92,246,.3)}
@media(prefers-reduced-motion:reduce){.send-btn,.messages .msg.new{animation:none}}

/* ZERO voice player: аккуратный неоновый плеер */
.voice-player{min-width:250px;gap:12px;padding:10px 12px 9px;border-radius:20px;border:1px solid rgba(205,190,255,.22);background:linear-gradient(135deg,rgba(14,10,36,.5),rgba(26,34,86,.38));box-shadow:inset 0 1px 0 rgba(255,255,255,.1),0 0 14px rgba(139,92,246,.18);transition:box-shadow .3s,border-color .3s}
.voice-player.playing{border-color:rgba(205,190,255,.5);box-shadow:inset 0 1px 0 rgba(255,255,255,.12),0 0 20px rgba(139,92,246,.4)}
.voice-play{width:44px;height:44px;padding:0;border:0;border-radius:50%;background:#fff;color:#6a3df0;box-shadow:0 0 14px rgba(190,160,255,.55),0 3px 10px rgba(0,0,0,.25);display:grid;place-items:center;transition:transform .15s,box-shadow .2s}
.messages .msg:not(.mine) .voice-play{background:var(--grad);color:#fff}
.voice-play:active{transform:scale(.92)}.voice-play:disabled{opacity:.6;box-shadow:none}
.voice-play .vi,.voice-download .vi{display:block;width:20px;height:20px}
.voice-player-wave{height:34px;gap:0;justify-content:space-between}
.voice-player-wave i{flex:0 0 2px;width:2px;min-width:2px;max-width:2px;border-radius:3px;background:rgba(255,255,255,.38);transition:background .15s,height .3s ease}
.voice-player-wave i.played{background:#fff;box-shadow:0 0 6px rgba(255,255,255,.55)}
.voice-player-meta{font-size:11px;font-weight:600;margin-top:4px;color:rgba(255,255,255,.8)}
.voice-download{width:32px;height:32px;padding:0;border:0;border-radius:50%;background:rgba(255,255,255,.1);color:rgba(255,255,255,.85);display:grid;place-items:center;transition:background .2s,transform .15s}
.voice-download .vi{width:16px;height:16px}.voice-download:active{transform:scale(.9)}
@media(hover:hover){.voice-download:hover{background:rgba(255,255,255,.22)}}
.link-btn{display:block;width:100%;background:none;border:0;color:var(--neon);font:inherit;font-size:13px;padding:12px 0 0;text-align:center;cursor:pointer;transition:opacity .2s}
.link-btn:hover{opacity:.8;text-decoration:underline}
.link-btn:disabled{opacity:.45;cursor:default;text-decoration:none}
.err.ok{color:#62dfa0}
.mail-panel{padding:6px 2px;text-align:left}
.mail-panel h2{margin:0 0 6px}

/* ZERO Studio unified design-token layer */
:root{
 --z-surface:rgba(23,22,32,1);--z-panel:rgba(32,30,42,1);--z-input:#111017;
 --z-menu:#211f2b;--z-line:#34313f;--z-icon:#aaa5b7;
 --z-voice-in:#302e3a;--z-voice-out:#554875;--z-status-on:#69c99c;
 --z-status-off:#9691a3;--z-reply:#a996d8;--z-radius:19px;
 --z-msg-width:82%;--z-font-scale:1;--z-surface-opacity:1;
 --z-app-bg:linear-gradient(145deg,#101016,#171520);
}
body{background:var(--z-app-bg)!important;font-size:calc(15px * var(--z-font-scale,1))}\n.btn,input,textarea,.card,.panel,.action-panel,.pcard{border-radius:var(--z-radius)}
.side,.dhead,.send,.voice-meter{background:var(--th-bar,var(--z-surface))!important}
.side{background:var(--th-side,var(--z-surface))!important;border-color:var(--z-line)}
.main{background:transparent!important}
.card,.panel,.action-panel,.pcard{background:var(--z-panel)!important;border-color:var(--z-line)}
.search input,.send #message,input,textarea,.th-row select{background:var(--z-input);border-color:var(--z-line)}
.icon-btn,.file-btn,.voice-btn{color:var(--z-icon)}
.toast,.action-message,.file-card,.media-error{background:var(--z-menu);border-color:var(--z-line)}
.action-item:active,.action-item:hover{background:var(--z-surface)}
.person.active{background:color-mix(in srgb,var(--v) 24%,var(--z-surface))}
.messages .msg{max-width:min(var(--z-msg-width),520px);border-radius:var(--z-radius);color:var(--th-mtx,var(--tx))}
.messages .msg:not(.mine){background:var(--th-other,var(--s3))}
.messages .msg.mine{background:var(--th-mine,var(--grad))}
.msg-reply{border-left-color:var(--z-reply);background:color-mix(in srgb,var(--z-reply) 12%,transparent)}
.msg.mine .msg-reply{border-left-color:var(--z-reply);background:rgba(0,0,0,.12)}
.reply-bar-mark{background:var(--z-reply)}
.reply-bar-copy b{color:var(--z-reply)}
/* Voice messages are part of the bubble surface, not a dark card inside it. */
.msg:has(.voice-player){padding:10px 12px!important}
.voice-player{width:100%;min-width:0;max-width:360px;padding:2px 1px!important;
 background:transparent!important;border:0!important;box-shadow:none!important;border-radius:0!important}
.msg:not(.mine) .voice-player{color:var(--th-mtx,var(--tx))}
.msg.mine .voice-player{color:#fff}
.msg:not(.mine) .voice-play{background:var(--z-voice-in);color:var(--th-mtx,var(--tx));box-shadow:none;border:1px solid color-mix(in srgb,var(--th-mtx,var(--tx)) 16%,transparent)}
.msg.mine .voice-play{background:var(--z-voice-out);color:#fff;box-shadow:none;border:1px solid rgba(255,255,255,.18)}
.voice-player-wave i{background:color-mix(in srgb,currentColor 34%,transparent)!important;box-shadow:none!important}
.voice-player-wave i.played{background:currentColor!important;box-shadow:0 0 5px color-mix(in srgb,currentColor 30%,transparent)!important}
.voice-player-meta{color:inherit!important;opacity:.76}
.voice-download{background:color-mix(in srgb,currentColor 10%,transparent);color:inherit}
.voice-player.playing .voice-play{animation:voiceSoftPulse 1.8s ease-in-out infinite}
@keyframes voiceSoftPulse{50%{transform:scale(1.045);filter:brightness(1.08)}}
.voice-meter .voice-wave i{background:linear-gradient(180deg,var(--a1,var(--v)),var(--a2,var(--v)))}
.presence-dot.online{background:var(--z-status-on);color:var(--z-status-on)}
.presence-dot.offline{background:var(--z-status-off);color:var(--z-status-off)}
.presence-chip{border-color:var(--z-line);background:var(--z-surface)}
.btn:not(.primary),.th-tab,.tab{background:var(--z-menu);border-color:var(--z-line)}
.btn.primary,.send-btn,.saved-open,.ptab.active,.th-tab.on{background:var(--grad)}
input:focus,textarea:focus{border-color:var(--v);box-shadow:0 0 0 3px color-mix(in srgb,var(--v) 22%,transparent)}
.th-color-pair{display:flex;align-items:center;gap:6px;flex:1;min-width:0}
.th-color-pair input[type=color]{flex:0 0 42px;width:42px;height:36px;padding:2px}
.th-color-pair input[type=text]{min-width:0;width:100%;padding:8px;font-size:13px;text-transform:uppercase}
.th-row input[type=range]{accent-color:var(--v)}
#thStudio .th-pw{border-color:var(--z-line)}
#thStudio .th-fs{background:var(--th-side,var(--z-surface));border-color:var(--z-line)}
#thStudio .th-fh,#thStudio .th-fi{background:var(--th-bar,var(--z-surface))}
@media(max-width:700px){
 .messages .msg{max-width:min(var(--z-msg-width),88%)}
 .voice-player{max-width:100%}
}


/* Reduce legacy neon styling; the active theme owns the visual language. */
.side{box-shadow:none!important;border-right:1px solid var(--z-line)!important}
.dhead{box-shadow:none!important;border-bottom:1px solid var(--z-line)!important}
.side-top .word{text-shadow:none!important}
.av{box-shadow:0 0 0 1px var(--z-line)!important}
.person.active{border-color:color-mix(in srgb,var(--v) 42%,var(--z-line))!important;box-shadow:none!important}
.messages .msg,.messages .msg.mine{border:1px solid color-mix(in srgb,var(--z-line) 72%,transparent)!important;box-shadow:0 3px 12px rgba(0,0,0,.12)!important}
.send{box-shadow:none!important;border-top:1px solid var(--z-line)!important}
.send #message{background:var(--z-input)!important;border-color:var(--z-line)!important}
.send #message:focus{border-color:var(--v)!important;box-shadow:0 0 0 3px color-mix(in srgb,var(--v) 20%,transparent)!important}
.send-btn{box-shadow:0 4px 14px color-mix(in srgb,var(--v) 22%,transparent)!important;animation:none!important}
.btn.primary{box-shadow:0 4px 14px color-mix(in srgb,var(--v) 20%,transparent)!important}
.ptab.active,.th-tab.on{box-shadow:none!important}
.toast,.panel{box-shadow:0 16px 48px rgba(0,0,0,.28)!important;border-color:var(--z-line)!important}
.messages .msg.new{animation:pop .25s ease both}
.logo{box-shadow:0 6px 18px color-mix(in srgb,var(--v) 22%,transparent)!important}
@media(prefers-reduced-motion:reduce){
 .voice-player.playing .voice-play{animation:none!important}
}


.pill{background:color-mix(in srgb,var(--v) 18%,var(--z-surface));color:var(--tx)}
.status-preview,.pcard,.profile-section-title{border-color:var(--z-line)}
.status-preview{background:var(--z-surface)}
.file-btn,.voice-btn{background:var(--z-menu);border-color:var(--z-line)}
.voice-meter{border-color:var(--z-line)}
.note .ic{color:var(--v)}
.profile-cover{background:linear-gradient(125deg,color-mix(in srgb,var(--v) 48%,#171620),var(--z-menu))}
.logo{background:var(--grad)}



/* ZERO v0.15 — unread pulse and profile layout fixes */
.chat-typing{color:var(--v)!important;font-weight:800}
.person.unread{position:relative!important;isolation:isolate;border:1px solid color-mix(in srgb,var(--v) 75%,white)!important;animation:zeroUnreadBorder var(--unread-speed,.7s) steps(2,end) infinite!important;overflow:hidden}
.person.unread::before{content:"";position:absolute;inset:0;z-index:0;pointer-events:none;border-radius:inherit;background:var(--v);opacity:0;animation:zeroUnreadFlash var(--unread-speed,.7s) steps(2,end) infinite!important}
.person.unread>*{position:relative;z-index:1}
.person.unread .pt b{font-weight:900}
.person .unread-badge{margin-left:auto;flex:none;min-width:22px;height:22px;padding:0 6px;border-radius:99px;background:var(--v);color:white;display:grid;place-items:center;font-size:11px;font-weight:900;box-shadow:0 0 0 2px var(--s1),0 0 14px color-mix(in srgb,var(--v) 75%,transparent)}
@keyframes zeroUnreadFlash{0%,100%{opacity:.04}50%{opacity:.42}}
@keyframes zeroUnreadBorder{0%,100%{box-shadow:0 0 0 1px color-mix(in srgb,var(--v) 35%,transparent),0 0 5px color-mix(in srgb,var(--v) 20%,transparent)}50%{box-shadow:0 0 0 2px color-mix(in srgb,var(--v) 90%,white),0 0 20px color-mix(in srgb,var(--v) 85%,transparent),inset 0 0 16px color-mix(in srgb,var(--v) 35%,transparent)}}
.profile-cover{height:clamp(170px,24vw,260px)!important;min-height:170px;margin:-1px -1px 0;position:relative;overflow:hidden;background:linear-gradient(125deg,#37206b,#6743b7 48%,#263d78);background-position:center!important;background-size:cover!important;background-repeat:no-repeat!important}
.profile-cover>img{display:block;position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center;z-index:0}
.profile-cover:after{z-index:1;pointer-events:none}
.profile-avatar-wrap{box-sizing:border-box!important;width:112px!important;height:112px!important;min-width:112px;min-height:112px;margin:-56px auto 12px!important;padding:0!important;position:relative!important;display:grid!important;place-items:center!important;flex:none!important;border:var(--avatar-ring-width,5px) solid color-mix(in srgb,var(--avatar-ring-color,#8064bd) var(--avatar-ring-opacity,100%),transparent)!important;border-radius:34px!important;background:transparent!important;z-index:2}
.profile-avatar-wrap .av,.profile-avatar-wrap .av.xl{box-sizing:border-box!important;width:100%!important;height:100%!important;min-width:0!important;min-height:0!important;margin:0!important;border:0!important;border-radius:27px!important;box-shadow:none!important}
@media(min-width:701px){.panel{max-height:92dvh}.profile-cover{height:230px!important;min-height:230px!important}}
.zero-rail{min-width:0;display:flex;align-items:center;justify-content:center;overflow:hidden;background:transparent;position:relative}
.zero-rail .rail-art{width:100%;height:100%;min-height:180px;background-image:var(--zero-rail-art,none);background-position:center;background-size:cover;background-repeat:no-repeat;opacity:.92}
.zero-rail.detached .rail-art{height:calc(100% - 28px);width:calc(100% - 10px);border:1px solid var(--z-line);border-radius:18px;box-shadow:0 10px 30px rgba(0,0,0,.24)}
#shell{grid-template-columns:48px 330px minmax(0,1fr) 48px!important}
@media(max-width:700px){.zero-rail{display:none!important}#shell{grid-template-columns:1fr!important}}

.zero-rail{min-width:0;display:flex;align-items:center;justify-content:center;overflow:hidden;background:transparent;position:relative}
.zero-rail .rail-art{width:100%;height:100%;min-height:180px;background-image:var(--zero-rail-art,none);background-position:center;background-size:cover;background-repeat:no-repeat;opacity:.92}
.zero-rail.detached .rail-art{height:calc(100% - 28px);width:calc(100% - 10px);border:1px solid var(--z-line);border-radius:18px;box-shadow:0 10px 30px rgba(0,0,0,.24)}
#shell{grid-template-columns:48px 330px minmax(0,1fr) 48px!important}
@media(max-width:700px){.zero-rail{display:none!important}#shell{grid-template-columns:1fr!important}}

/* ZERO v0.15 — spacious desktop workspace and full-width profile cover */
@media (min-width:701px){
  html,body{width:100%;min-width:0}
  /* Боковые декоративные полосы убраны: контент занимает всю ширину окна. */
  .zero-rail{display:none!important}
  #shell{
    width:100%;
    max-width:none!important;
    margin:0!important;
    grid-template-columns:clamp(270px,25vw,340px) minmax(0,1fr)!important;
  }
  .zero-rail{
    min-height:100dvh;
    padding:18px 10px;
    background:
      radial-gradient(ellipse at 50% 18%,rgba(139,92,246,.22),transparent 58%),
      linear-gradient(180deg,rgba(17,15,29,.96),rgba(10,12,22,.94));
    border-inline:1px solid rgba(164,139,220,.10);
  }
  .zero-rail:before,.zero-rail:after{
    content:"";position:absolute;pointer-events:none;border-radius:50%;
    width:clamp(100px,12vw,190px);height:clamp(100px,12vw,190px);
    border:1px solid rgba(180,157,255,.15);
    box-shadow:0 0 0 18px rgba(180,157,255,.025),0 0 0 42px rgba(180,157,255,.018);
  }
  .zero-rail:before{top:12%;left:50%;transform:translateX(-50%)}
  .zero-rail:after{bottom:13%;left:50%;transform:translateX(-50%);width:clamp(70px,8vw,130px);height:clamp(70px,8vw,130px);opacity:.65}
  .zero-rail .rail-art{position:relative;z-index:1;min-height:0;height:100%;border-radius:18px;opacity:.82}
  .zero-rail.detached .rail-art{height:calc(100% - 8px);width:100%;border-radius:20px}
  .side{min-width:0}
  .main{min-width:0;width:100%;background:
    radial-gradient(ellipse at 50% 0%,rgba(112,82,190,.08),transparent 55%),
    var(--z-app-bg,rgba(13,13,20,.6))}
}
@media (min-width:701px) and (max-width:980px){#shell{grid-template-columns:270px minmax(0,1fr)!important}}
@media (min-width:701px){
  #prof.sheet{padding:24px}
  #prof .panel{width:min(760px,calc(100vw - 48px));max-width:760px;max-height:94dvh;border-radius:28px}
  #prof .profile-hero{padding-left:clamp(20px,4vw,42px);padding-right:clamp(20px,4vw,42px)}
  #prof .profile-cover{
    width:calc(100% + 2px);
    height:clamp(250px,28vw,340px)!important;
    min-height:clamp(250px,28vw,340px)!important;
    margin:-1px -1px 0!important;
    border-radius:27px 27px 0 0;
  }
  #prof .profile-cover>img{width:100%;height:100%;object-fit:cover;object-position:center center}
  #prof .profile-avatar-wrap{margin-top:-58px!important}
}
@media(max-width:700px){
  #shell{width:100%;max-width:none}
  #prof .panel{width:min(560px,100%)}
}

/* ZERO polish: predictable image sizing and clean desktop workspace */
@media(min-width:701px){
  #shell{grid-template-columns:clamp(270px,25vw,340px) minmax(0,1fr)!important}
  .zero-rail{display:none!important}
}
.messages .media-preview{
  width:auto!important;height:auto!important;
  max-width:min(100%,min(68vw,560px))!important;
  max-height:min(58dvh,620px)!important;
  object-fit:contain!important;object-position:center;
}
.msg:has(.media-preview){max-width:min(90%,600px)!important}
.profile-cover{isolation:isolate}
.profile-cover>img{
  object-fit:cover!important;
  object-position:center center!important;
  image-rendering:auto;
}
.image-viewer img{
  width:auto;height:auto;max-width:100%;max-height:calc(100dvh - 100px);
  object-fit:contain;
}
.icon-btn,.file-btn,.voice-btn,.send-btn,.btn{
  -webkit-tap-highlight-color:transparent;
}
button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{
  outline:2px solid color-mix(in srgb,var(--v) 78%,white);
  outline-offset:2px;
}

.icon-btn{color:var(--z-icon)!important}
.icon-btn:hover,.icon-btn:focus-visible{color:var(--z-icon-active)!important}
.icon-btn .ic,.file-btn .ic,.voice-btn .ic{stroke:currentColor}

@media(max-width:700px){
  .messages .media-preview{max-width:min(100%,84vw)!important;max-height:52dvh!important}
  .msg:has(.media-preview){max-width:92%!important}
}

/* ZERO additions: blocked list, emoji picker and circular video notes */
.blocked-manage{margin:2px 12px 8px;padding:9px 12px;border:1px solid var(--line);border-radius:11px;background:var(--s1);color:var(--mu);text-align:left;font-size:12px}
.blocked-manage:hover{color:var(--tx);border-color:var(--v)}
.emoji-picker{position:fixed;z-index:85;width:min(340px,calc(100vw - 20px));max-height:min(52dvh,calc(100dvh - env(safe-area-inset-top) - env(safe-area-inset-bottom) - 20px));overflow:auto;overscroll-behavior:contain;padding:10px;border:1px solid var(--line);border-radius:18px;background:color-mix(in srgb,var(--th-bar,var(--s2)) 94%,transparent);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);box-shadow:0 16px 50px #0008;display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;scrollbar-width:thin}
.emoji-picker button{border:0;border-radius:9px;background:transparent;font-size:23px;padding:5px}.emoji-picker button:hover{background:var(--s3)}
.circle-btn{font-size:17px;color:#ff7777}.circle-btn.recording{background:#5b2028;color:#fff;animation:pulse 1s infinite}.circle-btn:disabled{opacity:.55;cursor:wait}
.circle-preview{position:fixed;inset:0;z-index:90;background:rgba(0,0,0,.78);display:grid;place-items:center;padding:calc(16px + env(safe-area-inset-top)) 16px calc(16px + env(safe-area-inset-bottom))}
.circle-preview-card{width:min(390px,94vw);max-height:calc(100dvh - 32px - env(safe-area-inset-top) - env(safe-area-inset-bottom));overflow:auto;padding:18px;border:1px solid var(--line);border-radius:24px;background:var(--z-panel,var(--s2));display:grid;justify-items:center;gap:13px;box-shadow:0 24px 80px #0009}
.circle-head{width:100%;display:flex;align-items:center;justify-content:space-between;font-variant-numeric:tabular-nums}.circle-head span{font-size:18px;font-weight:800;letter-spacing:1px}
.circle-camera-wrap{position:relative;width:min(270px,70vw);aspect-ratio:1;border-radius:50%;overflow:hidden;background:#08080b;box-shadow:0 0 0 1px rgba(255,255,255,.16)}
.circle-camera-wrap video{display:block;width:100%;height:100%;object-fit:cover;border-radius:50%}
.circle-camera-wrap.is-recording{outline:3px solid #ff5368;outline-offset:5px;animation:circleRing 1.4s ease-in-out infinite}
.circle-rec-dot{position:absolute;top:17px;right:20px;width:13px;height:13px;border-radius:50%;background:#ff334f;box-shadow:0 0 14px #ff334f}
.circle-camera-tools,.circle-preview-actions{display:flex;gap:9px;width:100%}.circle-camera-tools button,.circle-preview-actions button{flex:1;min-width:0;padding:11px 8px;font-size:13px}
.circle-upload-state{width:100%;font-size:12px;color:var(--mu);text-align:center}
@keyframes circleRing{50%{box-shadow:0 0 0 8px rgba(255,65,90,.12)}}
.media-video.circle-video{width:220px;height:220px;max-width:min(68vw,260px);max-height:min(68vw,260px);aspect-ratio:1;border-radius:50%;object-fit:cover;background:#08080b}
.circle-message{position:relative;width:220px;height:220px;max-width:min(68vw,260px);max-height:min(68vw,260px);aspect-ratio:1;border-radius:50%;overflow:hidden;background:#08080b}
.circle-message video{width:100%;height:100%;object-fit:cover;border-radius:50%;display:block}
.circle-message .circle-play{position:absolute;inset:0;margin:auto;width:54px;height:54px;border:0;border-radius:50%;background:rgba(10,10,16,.68);color:white;font-size:22px;display:grid;place-items:center;backdrop-filter:blur(8px)}
.media-video.circle-video{width:220px;height:220px;max-width:min(68vw,260px);max-height:min(68vw,260px);aspect-ratio:1;border-radius:50%;object-fit:cover;background:#08080b}
.send{position:relative}
.dialog{position:relative;isolation:isolate;background:transparent!important}
.dialog:before{content:"";position:absolute;inset:0;z-index:0;pointer-events:none;background:var(--th-chatbg,transparent);filter:blur(var(--z-chat-blur,0px))}
.messages{position:relative;z-index:1;background:transparent!important}
.messages:before{content:none!important;display:none!important}
.dhead,.send,.voice-meter,.reply-bar{position:relative;z-index:2}

html.zero-no-animations *,html.zero-no-animations *::before,html.zero-no-animations *::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}
html.zero-no-animations .btn.loading::after{animation:none!important;border-top-color:rgba(255,255,255,.4);border-right-color:#fff}
html.zero-no-animations .sk,html.zero-no-animations .sk-msg{animation:none!important;opacity:.72}html.zero-no-animations .zero-particles,html.zero-no-animations .tab-shard-layer{display:none!important}
@media(prefers-reduced-motion:reduce){html *,html *::before,html *::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}}

/* ZERO v0.19: per-effect animation controls */
.animation-custom-head{display:flex;align-items:center;gap:10px;padding:12px 0 7px;font-size:13px;color:var(--mu)}
.animation-custom-head span{flex:1}.animation-custom-head b{font-variant-numeric:tabular-nums;color:var(--v);font-size:12px}
.animation-expand{border:1px solid var(--line);background:var(--s3);color:var(--tx);border-radius:9px;width:32px;height:30px;font-size:19px;line-height:1;cursor:pointer;transition:transform .18s ease}
.animation-expand[aria-expanded="true"]{transform:rotate(180deg)}
.animation-options{border:1px solid var(--line);background:var(--s1);border-radius:13px;padding:5px 12px;margin:4px 0 12px}
.animation-option{display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--line);font-size:13px;cursor:pointer}
.animation-option:last-of-type{border-bottom:0}.animation-option span{flex:1;line-height:1.35}.animation-option input{width:18px;height:18px;accent-color:var(--v);flex:none}
/* Selected chat highlighting/hover transitions are a separate real effect. */
html.zero-no-anim-chat_selection .person,html.zero-no-anim-chat_selection .person *,html.zero-no-anim-chat_selection .person::before,html.zero-no-anim-chat_selection .person::after{transition:none!important;animation:none!important}
html.zero-no-anim-screen_transitions .view-in,html.zero-no-anim-screen_transitions .head-sw.swap,html.zero-no-anim-screen_transitions .dialog.in,html.zero-no-anim-screen_transitions .image-viewer,html.zero-no-anim-screen_transitions .note,html.zero-no-anim-screen_transitions .empty{animation:none!important;transition:none!important}
html.zero-no-anim-tab_transitions .tab,html.zero-no-anim-tab_transitions .ptab,html.zero-no-anim-tab_transitions .tab-shard,html.zero-no-anim-tab_transitions .tab-shard-layer{animation:none!important;transition:none!important}
html.zero-no-anim-tab_transitions .tab-shard-layer{display:none!important}
html.zero-no-anim-message_appearance .msg.new,html.zero-no-anim-message_appearance .msg.swipe-done,html.zero-no-anim-message_appearance .reply-bar,html.zero-no-anim-message_appearance .voice-meter.active{animation:none!important;transition:none!important}
html.zero-no-anim-message_delete .msg.deleting,html.zero-no-anim-message_delete .zero-particle-group,html.zero-no-anim-message_delete .zero-particle{animation:none!important;transition:none!important}
html.zero-no-anim-message_delete .zero-particle-group,html.zero-no-anim-message_delete .zero-particle{display:none!important}
html.zero-no-anim-windows .panel,html.zero-no-anim-windows .action-overlay,html.zero-no-anim-windows .action-panel,html.zero-no-anim-windows .emoji-picker,html.zero-no-anim-windows .sheet-bg,html.zero-no-anim-windows .toast{animation:none!important;transition:none!important}
html.zero-no-anim-button_effects button:not(.voice-btn.recording):not(.circle-btn.recording),html.zero-no-anim-button_effects .btn,html.zero-no-anim-button_effects .icon-btn,html.zero-no-anim-button_effects .send-btn,html.zero-no-anim-button_effects .voice-btn:not(.recording),html.zero-no-anim-button_effects .file-btn:not(.circle-btn.recording){animation:none!important;transition:none!important}
html.zero-no-anim-branding .logo,html.zero-no-anim-branding .brand-z,html.zero-no-anim-branding .saved-shape{animation:none!important;transition:none!important}
html.zero-no-anim-unread .person.unread,html.zero-no-anim-unread .person.unread::before{animation:none!important;transition:none!important}
html.zero-no-anim-loading .sk,html.zero-no-anim-loading .sk-msg,html.zero-no-anim-loading .btn.loading::after{animation:none!important}
html.zero-no-anim-recording .voice-live-dot,html.zero-no-anim-recording .voice-btn.recording,html.zero-no-anim-recording .circle-btn.recording,html.zero-no-anim-recording .circle-camera-wrap.is-recording,html.zero-no-anim-recording .circle-rec-dot{animation:none!important;transition:none!important}
html.zero-no-anim-media_playback .voice-player.playing .voice-play,html.zero-no-anim-media_playback .audio-visualizer,html.zero-no-anim-media_playback .video-playing-indicator{animation:none!important;transition:none!important}


</style></head><body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
<symbol id="i-logo" viewBox="0 0 24 24"><path d="M6 19V5l12 14V5"/></symbol>
<symbol id="i-send" viewBox="0 0 24 24"><path d="M22 2 11 13"/><path d="M22 2l-7 20-4-9-9-4z"/></symbol>
<symbol id="i-mic" viewBox="0 0 24 24"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></symbol>
<symbol id="i-back" viewBox="0 0 24 24"><path d="M15 18l-6-6 6-6"/></symbol>
<symbol id="i-logout" viewBox="0 0 24 24"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/></symbol>
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></symbol>
<symbol id="i-close" viewBox="0 0 24 24"><path d="M18 6 6 18"/><path d="M6 6l12 12"/></symbol>
<symbol id="i-bell" viewBox="0 0 24 24"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></symbol>
<symbol id="i-bell-off" viewBox="0 0 24 24"><path d="M10.6 5.2A6 6 0 0 1 18 11c0 2.2.4 3.6 1.1 4.5"/><path d="M6 8v3c0 4-2 4-2 6h12"/><path d="M10 21h4"/><path d="m3 3 18 18"/></symbol>
<symbol id="i-edit" viewBox="0 0 24 24"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></symbol>
<symbol id="i-chat" viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></symbol>
<symbol id="i-reply" viewBox="0 0 24 24"><path d="M9 17 4 12l5-5"/><path d="M20 18v-2a4 4 0 0 0-4-4H4"/></symbol>
<symbol id="i-copy" viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/></symbol>
<symbol id="i-trash" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="m19 6-1 14H6L5 6"/><path d="M10 11v5M14 11v5"/></symbol>
<symbol id="i-trash-2" viewBox="0 0 24 24"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="m19 6-1 14H6L5 6"/></symbol>
<symbol id="i-image" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></symbol>
<symbol id="i-rotate-ccw" viewBox="0 0 24 24"><path d="M3 7v5h5"/><path d="M3.5 12a9 9 0 1 0 2.6-6.4L3 9"/></symbol>
</svg>

<section id="auth" class="auth"><div class="auth-box">
<div class="logo lg"><span class="brand-z">Z</span></div><div class="word">ZERO</div><div class="muted" style="font-size:12px;margin-top:6px">v0.19</div>
<div id="authHead" class="head-sw"><h1 id="authTitle">С возвращением</h1><p id="authSub" class="muted">Войди, чтобы продолжить общение</p></div>
<div class="card"><div id="tabs" class="tabs" data-mode="login"><button type="button" id="loginTab" class="tab active">Вход</button><button type="button" id="regTab" class="tab">Регистрация</button></div>
<form id="authForm"><label id="usernameLabel" for="username">Имя или почта</label><input id="username" minlength="3" maxlength="254" placeholder="Имя пользователя или почта" autocomplete="username" autocapitalize="none" required>
<div id="regEmailBox" class="hidden"><label for="regEmail">Электронная почта</label><input id="regEmail" type="email" maxlength="254" placeholder="name@example.com" autocomplete="email" autocapitalize="none"><div class="hint">На неё придёт код подтверждения. Одна почта — один аккаунт.</div></div>
<label for="password">Пароль</label><input id="password" type="password" minlength="6" placeholder="Минимум 6 символов" autocomplete="current-password" required>
<button id="authBtn" class="btn primary"><span>Войти</span></button><button type="button" id="forgotLink" class="link-btn">Забыли пароль?</button><div id="error" class="err" role="alert"></div></form>
<form id="regCodeForm" class="hidden"><label for="rcCode">Код из письма</label><input id="rcCode" inputmode="numeric" maxlength="6" placeholder="123456" autocomplete="one-time-code" required>
<div id="rcHint" class="hint"></div>
<button id="rcBtn" class="btn primary" style="margin-top:18px"><span>Подтвердить и войти</span></button>
<button type="button" id="rcAgain" class="link-btn">Отправить код ещё раз</button>
<button type="button" id="rcBack" class="link-btn">← Изменить данные</button><div id="rcMsg" class="err" role="alert"></div></form>
<form id="forgotForm" class="hidden"><label for="fpEmail">Электронная почта</label><input id="fpEmail" type="email" maxlength="254" placeholder="name@example.com" autocomplete="email" autocapitalize="none" required>
<div class="hint">Отправим ссылку для восстановления на почту, привязанную к аккаунту.</div>
<button id="fpBtn" class="btn primary" style="margin-top:18px"><span>Отправить ссылку</span></button>
<button type="button" id="fpBack" class="link-btn">← Назад ко входу</button><div id="fpMsg" class="err" role="alert"></div></form>
<form id="resetForm" class="hidden"><label for="rpPass">Новый пароль</label><input id="rpPass" type="password" minlength="6" placeholder="Минимум 6 символов" autocomplete="new-password" required>
<label for="rpPass2">Повтори пароль</label><input id="rpPass2" type="password" minlength="6" placeholder="Ещё раз" autocomplete="new-password" required>
<button id="rpBtn" class="btn primary" style="margin-top:18px"><span>Сменить пароль</span></button>
<button type="button" id="rpBack" class="link-btn">← К входу</button><div id="rpMsg" class="err" role="alert"></div></form>
</div><div class="version">ZERO v0.19</div>
</div></section>

<div id="shell" class="shell hidden">
<aside class="zero-rail" id="leftRail"><div class="rail-art"></div></aside>
<aside class="side">
<div class="side-top"><div class="logo sm"><span class="brand-z">Z</span></div><span class="word">ZERO</span><span class="muted" style="font-size:11px;margin-left:auto">v0.19</span></div>
<div class="search"><svg class="ic"><use href="#i-search"/></svg><input id="q" placeholder="Поиск людей" autocomplete="off"></div>
<div class="ptabs"><button type="button" id="tabChats" class="ptab active">Чаты</button><button type="button" id="tabUsers" class="ptab">Люди</button></div><button type="button" id="blockedBtn" class="blocked-manage">Заблокированные</button><div id="users" class="users"></div>
<div class="me"><button id="meBtn" class="me-btn"><div id="meAv" class="av"></div><div class="pt"><b id="meName"></b><span id="meSub"></span></div></button>
<button id="logout" class="icon-btn" aria-label="Выйти"><svg class="ic"><use href="#i-logout"/></svg></button></div><div class="version">ZERO v0.19</div>
</aside>
<main class="main">
<div id="empty" class="empty"><div class="saved-card"><div class="saved-icon"><span class="saved-shape" aria-hidden="true"></span></div><h3>Сохранённое</h3><p>Твоё личное пространство для сообщений, заметок, фотографий и файлов.</p><button class="saved-open" id="savedOpen" type="button">Открыть сохранённое</button></div></div>
<section id="dialog" class="dialog hidden">
<div class="dhead"><button id="back" class="icon-btn back" aria-label="Назад"><svg class="ic"><use href="#i-back"/></svg></button>
<button id="peerBtn" class="peer"><div id="peerAv" class="av"></div><div class="pt"><b id="chatName"></b><span id="chatSt"></span></div></button></div>
<div id="messages" class="messages"><div id="chatDateFloat" class="chat-date-float hidden"><button id="chatDateTrigger" class="chat-date-trigger" type="button"><span id="chatDateLabel">История</span><span class="date-caret">▼</span></button><div id="chatDateMenu" class="chat-date-menu hidden"></div></div></div>
<div id="voiceMeter" class="voice-meter" aria-live="polite"><div class="voice-live"><span class="voice-live-dot"></span><span>Запись</span></div><div id="voiceWave" class="voice-wave" aria-label="Уровень звука"></div><span id="voiceTime" class="voice-time">00:00</span><span class="voice-meter-hint">Нажми микрофон, чтобы отправить</span></div>
<div id="replyBar" class="reply-bar hidden"><div class="reply-bar-mark"></div><div class="reply-bar-copy"><b id="replyBarName">Ответ</b><span id="replyBarText"></span></div><button id="replyCancel" type="button" aria-label="Отменить ответ">×</button></div>
<form id="sendForm" class="send"><button id="fileBtn" class="file-btn" type="button" title="Фото, видео или файл">＋</button><input id="fileInput" type="file" hidden><input id="message" maxlength="2000" placeholder="Написать сообщение..." autocomplete="off"><button id="emojiBtn" class="file-btn emoji-btn" type="button" title="Эмодзи" aria-label="Открыть эмодзи">☺</button><button id="circleBtn" class="file-btn circle-btn" type="button" title="Записать видеосообщение" aria-label="Записать видеосообщение">●</button><button id="voiceBtn" class="voice-btn" type="button" title="Записать голосовое сообщение" aria-label="Записать голосовое сообщение"><svg class="ic"><use href="#i-mic"/></svg></button><button id="sendBtn" class="send-btn" aria-label="Отправить"><svg class="ic"><use href="#i-send"/></svg></button></form>
</section>
</main><aside class="zero-rail" id="rightRail"><div class="rail-art"></div></aside></div>

<div id="prof" class="sheet hidden"><div id="profBg" class="sheet-bg"></div>
<div class="panel"><button id="profX" class="icon-btn x" aria-label="Закрыть"><svg class="ic"><use href="#i-close"/></svg></button>
<div id="profBody"></div>
<form id="profForm" class="pform hidden"><div class="profile-section-title">Оформление</div><label for="pfAvatarFile">Фото профиля</label><input id="pfAvatarFile" type="file" accept="image/png,image/jpeg,image/webp"><label for="pfCoverFile">Обложка профиля</label><input id="pfCoverFile" type="file" accept="image/png,image/jpeg,image/webp"><div class="hint">Изображения сохраняются в аккаунте и будут видны на других устройствах.</div><div class="profile-section-title">Рамка аватара</div>
<label for="pfRingColor">Цвет обводки</label><input id="pfRingColor" class="color-input" type="color" value="#8064bd">
<label for="pfRingOpacity">Прозрачность обводки</label><input id="pfRingOpacity" type="range" min="0" max="1" step=".05" value="1">
<label for="pfRingWidth">Толщина (0 — убрать)</label><input id="pfRingWidth" type="range" min="0" max="12" step="1" value="5">
<div class="profile-section-title">Профиль</div><label for="pfName">Отображаемое имя</label><input id="pfName" maxlength="32" placeholder="Как тебя называть">
<label for="pfStatus">Короткая подпись в профиле</label><input id="pfStatus" maxlength="60" placeholder="Например, люблю музыку">
<label for="pfBio">О себе</label><textarea id="pfBio" maxlength="300" placeholder="Пара слов о тебе"></textarea>
<div class="profile-section-title">Мой статус — когда я в сети</div><label for="pfOnlineText">Текст статуса</label><input id="pfOnlineText" maxlength="32" placeholder="Например: Досихпор здесь">
<label for="pfOnlineColor">Цвет статуса</label><input id="pfOnlineColor" class="color-input" type="color" value="#62dfa0">
<div class="profile-section-title">Мой статус — когда меня нет</div><label for="pfOfflineText">Текст статуса</label><input id="pfOfflineText" maxlength="32" placeholder="Например: Отошёл ненадолго">
<label for="pfOfflineColor">Цвет статуса</label><input id="pfOfflineColor" class="color-input" type="color" value="#a69bbd">
<div class="profile-section-title">Анимации интерфейса</div>
<div class="toggle-row animation-master-row"><div><b>Отключить все анимации</b><div class="hint">Главная галочка выбирает все пункты ниже. Можно отключать эффекты по одному.</div></div><input id="pfAnimations" type="checkbox"></div>
<div class="animation-custom-head"><span>Отключить отдельно</span><button id="pfAnimationsExpand" type="button" class="animation-expand" aria-expanded="false" aria-controls="pfAnimationOptions">⌄</button><b id="pfAnimationsCount">(0/12)</b></div>
<div id="pfAnimationOptions" class="animation-options hidden">
 <label class="animation-option"><span>Выделение и наведение на чат (в том числе на ПК)</span><input type="checkbox" data-animation="chat_selection"></label>
 <label class="animation-option"><span>Переходы между экранами и открытие чата</span><input type="checkbox" data-animation="screen_transitions"></label>
 <label class="animation-option"><span>Переключение вкладок</span><input type="checkbox" data-animation="tab_transitions"></label>
 <label class="animation-option"><span>Появление сообщений и панели ответа</span><input type="checkbox" data-animation="message_appearance"></label>
 <label class="animation-option"><span>Эффект удаления сообщения и частицы</span><input type="checkbox" data-animation="message_delete"></label>
 <label class="animation-option"><span>Открытие меню, окон и всплывающих панелей</span><input type="checkbox" data-animation="windows"></label>
 <label class="animation-option"><span>Анимации кнопок, наведения и нажатия</span><input type="checkbox" data-animation="button_effects"></label>
 <label class="animation-option"><span>Логотип ZERO и декоративные элементы</span><input type="checkbox" data-animation="branding"></label>
 <label class="animation-option"><span>Мигание и подсветка непрочитанных чатов</span><input type="checkbox" data-animation="unread"></label>
 <label class="animation-option"><span>Скелетоны и индикатор загрузки</span><input type="checkbox" data-animation="loading"></label>
 <label class="animation-option"><span>Пульсация индикаторов записи голоса и видео</span><input type="checkbox" data-animation="recording"></label>
 <label class="animation-option"><span>Анимация воспроизведения голосовых</span><input type="checkbox" data-animation="media_playback"></label>
 <div class="hint">Галочка означает отключить именно этот эффект. Остальные эффекты продолжат работать.</div>
</div>
<div class="profile-section-title">Галочки сообщений</div>
<label for="pfReceiptColor">Цвет двух галочек «Прочитано»</label><input id="pfReceiptColor" class="color-input" type="color" value="#c6a8ff">
<div class="hint">Одна галочка — сообщение сохранено на сервере. Две обычные — доставлено на устройство собеседника. Две цветные — прочитано.</div>
<div class="toggle-row"><div><b>Показывать пользовательские статусы</b><div class="hint">Если выключить, вместо чужих статусов ты будешь видеть свой вариант или стандартный статус</div></div><input id="pfShareStatus" type="checkbox" checked></div>
<div class="hint">Твои личные настройки не меняют статусы других людей. Можно в любой момент изменить их или вернуть стандартные.</div>
<div class="acts"><button type="button" id="pfCancel" class="btn">Отмена</button><button type="button" id="pfReset" class="btn">Сбросить</button><button id="pfSave" class="btn primary"><span>Сохранить</span></button></div></form></div></div>
<div id="emojiPicker" class="emoji-picker hidden" role="dialog" aria-label="Выбор эмодзи"></div>
<div id="circlePreview" class="circle-preview hidden" role="dialog" aria-modal="true" aria-label="Видеосообщение"><div class="circle-preview-card"><div class="circle-head"><b id="circleTitle">Видеосообщение</b><span id="circleTimer">00:00</span></div><div class="circle-camera-wrap" id="circleCameraWrap"><video id="circlePreviewVideo" autoplay muted playsinline></video><span id="circleRecDot" class="circle-rec-dot hidden"></span></div><div class="circle-camera-tools"><button id="circleSwitch" type="button" class="btn">↻ Переключить камеру</button><button id="circleStop" type="button" class="btn primary hidden">■ Остановить</button></div><div class="circle-preview-actions"><button id="circleCancel" type="button" class="btn">Удалить</button><button id="circleRetake" type="button" class="btn hidden">Перезаписать</button><button id="circleSend" type="button" class="btn primary hidden">Отправить</button></div><div id="circleUploadState" class="circle-upload-state hidden" aria-live="polite"></div></div></div>
<div id="toast" class="toast"></div>
<div id="actionOverlay" class="action-overlay hidden" role="dialog" aria-modal="true" aria-labelledby="actionTitle">
  <section class="action-panel">
    <div class="action-head">
      <div id="actionTitle" class="action-title">Действия</div>
      <div id="actionSubtitle" class="action-subtitle"></div>
      <button id="actionClose" class="icon-btn action-close" type="button" aria-label="Закрыть">×</button>
    </div>
    <div id="actionContent" class="action-list"></div>
  </section>
</div>

<script>
const $=id=>document.getElementById(id);
const ic=n=>'<svg class="ic"><use href="#i-'+n+'"/></svg>';
let token=localStorage.getItem('nx_token')||'',me=JSON.parse(localStorage.getItem('nx_user')||'null'),myProf=null,selected=null,register=false,lastId=-1,timer=null,tick=0,users=[],usersSig='',busy=false,curProf=null,tt=null,tab='chats',chats=[],chatsSig='';
let messageLoadSeq=0,messageLoadBusy=false,messageLoadQueued=false,messageLoadQueuedSilent=true,usersLoadBusy=false,chatsLoadBusy=false,replyingTo=null;
let notificationCursor=0,notificationBusy=false;
const notificationsEnabled=()=>localStorage.getItem('zero_notifications')==='1';
async function initNotifications(){
  try{const d=await api('/api/notifications');notificationCursor=Number(d.cursor||0)}catch(e){}
}
async function pollNotifications(){
  if(notificationBusy||!notificationsEnabled()||!token)return;
  notificationBusy=true;
  try{
    const d=await api('/api/notifications?after='+notificationCursor);
    notificationCursor=Math.max(notificationCursor,Number(d.cursor||notificationCursor));
    for(const n of (d.notifications||[])){
      if(selected&&Number(selected.id)===Number(n.sender_id))continue;
      const title=n.display_name||n.username||'Новое сообщение';
      const body=n.body||((n.kind==='image')?'📷 Фото':(n.kind==='audio')?'🎙 Голосовое сообщение':(n.kind==='video')?'🎬 Видео':'📎 Файл');
      if('Notification'in window&&Notification.permission==='granted'){
        const note=new Notification(title,{body,tag:'zero-'+n.id,icon:'/favicon.ico'});
        note.onclick=()=>{window.focus();const u=users.find(x=>Number(x.id)===Number(n.sender_id));if(u)openUser(u);note.close()};
      }
      if(document.hidden)toast('Новое сообщение от '+title);
    }
  }catch(e){}finally{notificationBusy=false}
}
const contactPrefs=JSON.parse(localStorage.getItem('zero_contact_prefs')||'{}');
const hiddenMessages=JSON.parse(localStorage.getItem('zero_hidden_messages')||'[]');
const savePrefs=()=>localStorage.setItem('zero_contact_prefs',JSON.stringify(contactPrefs));
const nm=u=>u.isSaved?'Сохранённое':(contactPrefs[u.id]?.name||u.display_name||u.username);
function onlineNow(u){if(u&&u.id===me?.id)return true;if(u.is_online!==undefined)return !!u.is_online;let raw=String(u.last_seen||'').trim();if(!raw)return false;if(!/[zZ]|[+-]\d{2}:?\d{2}$/.test(raw))raw=raw.replace(' ','T')+'Z';else raw=raw.replace(' ','T').replace(/([+-]\d{2})$/, '$1:00');const t=Date.parse(raw);return Number.isFinite(t)&&Date.now()-t<60000}
function ownPresenceText(){const online=onlineNow(myProf||{});const p=myProf||{};return online?(p.online_text||'В сети'):(p.offline_text||'Не в сети')}
function presenceInfo(u){const online=onlineNow(u),own=u.id===me?.id,viewerAllows=(myProf?.show_custom_statuses===true||myProf?.show_custom_statuses===1);let txt,color;if(own||viewerAllows){txt=online?(u.online_text||'В сети'):(u.offline_text||'Не в сети');color=online?(u.online_color||'#62dfa0'):(u.offline_color||'#a69bbd')}else{txt=ownPresenceText();color=onlineNow(myProf||{})?(myProf?.online_color||'#62dfa0'):(myProf?.offline_color||'#a69bbd')}return {online,text:txt,color};}
const savedUser=()=>({id:me.id,username:me.username,display_name:'Сохранённое',status:'Личное хранилище',isSaved:true,last_body:'Личные заметки и файлы'});
const cid=()=>(window.crypto&&crypto.randomUUID)?crypto.randomUUID():Date.now()+'-'+Math.random().toString(36).slice(2);
function h(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function hue(s){let v=0;for(const c of s)v=(v*31+c.charCodeAt(0))%360;return v}
function paint(el,u){const pref=contactPrefs[u.id],a=hue(u.username),accountAvatar=u.avatar_data&&(/^data:image\/(png|jpeg|webp);base64,/.test(u.avatar_data));const chosen=(u.id===me?.id&&accountAvatar)?u.avatar_data:(pref?.avatar|| (accountAvatar?u.avatar_data:''));if(chosen){el.textContent='';el.style.backgroundImage='url('+chosen+')';el.style.backgroundSize='cover';el.style.backgroundPosition='center';return}el.style.backgroundImage='';el.textContent=nm(u)[0].toUpperCase();el.style.background='linear-gradient(135deg,hsl('+a+' 62% 48%),hsl('+((a+55)%360)+' 62% 36%))'}

let actionReturnFocus=null;
function closeActionSheet(){
  const ov=$('actionOverlay');
  if(!ov.classList.contains('hidden'))ov.classList.add('hidden');
  $('actionContent').innerHTML='';
  if(actionReturnFocus&&actionReturnFocus.isConnected){try{actionReturnFocus.focus()}catch(e){}}
  actionReturnFocus=null;
}
function openActionSheet(title,subtitle,items){
  const ov=$('actionOverlay'),content=$('actionContent');
  actionReturnFocus=document.activeElement;
  $('actionTitle').textContent=title;
  $('actionSubtitle').textContent=subtitle||'';
  content.innerHTML='';
  items.forEach(item=>{
    if(item.separator){const sep=h('div','action-separator');content.append(sep);return}
    const b=h('button','action-item'+(item.danger?' danger':''));
    b.type='button';
    if(item.icon)b.insertAdjacentHTML('afterbegin',ic(item.icon));
    const label=h('span','',item.label);
    b.append(label);
    b.onclick=()=>{closeActionSheet();try{item.run()}catch(e){toast('Не удалось выполнить действие')}};
    content.append(b);
  });
  ov.classList.remove('hidden');
  const first=content.querySelector('button');
  if(first)first.focus();
}
function showActionConfirm(title,description,confirmLabel,onConfirm,danger=true){
  const content=$('actionContent');
  openActionSheet(title,description,[]);
  content.innerHTML='';
  const msg=h('div','action-message',description||'');
  content.append(msg);
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const yes=h('button','btn primary',confirmLabel||'Подтвердить');yes.type='button';
  if(danger)yes.style.background='linear-gradient(135deg,#d9485f,#a92e4b)';
  yes.onclick=()=>{closeActionSheet();onConfirm()};
  actions.append(cancel,yes);content.append(actions);
}
function contactMenu(u){
  if(!u||u.isSaved)return;
  openActionSheet('Настройки контакта',nm(u),[
    {icon:'edit',label:'Изменить личное имя',run:()=>editContactName(u)},
    {icon:'image',label:'Установить личную аватарку',run:()=>chooseContactAvatar(u)},
    {separator:true},
    {icon:'rotate-ccw',label:'Сбросить мои настройки',danger:true,run:()=>showActionConfirm('Сбросить настройки контакта?','Личное имя и аватарка этого контакта будут сброшены только на этом устройстве.','Сбросить',()=>{
      delete contactPrefs[u.id];savePrefs();renderUsers();if(selected?.id===u.id)headFill();
    })}
  ]);
}
function editContactName(u){
  openActionSheet('Личное имя', 'Это имя будет видно только тебе.', []);
  const content=$('actionContent');content.innerHTML='';
  const input=h('input');input.type='text';input.maxLength=32;input.placeholder='Имя контакта';input.value=contactPrefs[u.id]?.name||'';
  content.append(input);
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const save=h('button','btn primary','Сохранить');save.type='button';
  save.onclick=()=>{contactPrefs[u.id]=contactPrefs[u.id]||{};contactPrefs[u.id].name=input.value.trim();if(!contactPrefs[u.id].name)delete contactPrefs[u.id].name;savePrefs();closeActionSheet();renderUsers();if(selected?.id===u.id)headFill()};
  actions.append(cancel,save);content.append(actions);input.focus();
}
function chooseContactAvatar(u){
  const inp=document.createElement('input');inp.type='file';inp.accept='image/*';
  inp.onchange=()=>{const f=inp.files?.[0];if(!f)return;if(f.size>1200*1024){toast('Фото до 1,2 МБ');return}
    const r=new FileReader();r.onload=()=>{contactPrefs[u.id]=contactPrefs[u.id]||{};contactPrefs[u.id].avatar=r.result;try{savePrefs()}catch(e){toast('Не хватило места для сохранения фото');return}renderUsers();if(selected?.id===u.id)headFill();toast('Аватарка сохранена только у тебя')};r.readAsDataURL(f)};
  inp.click();
}
function editMessage(m){
  openActionSheet('Изменить сообщение','Изменения увидит собеседник.',[]);
  const content=$('actionContent');content.innerHTML='';
  const area=h('textarea','action-textarea');area.maxLength=2000;area.value=m.body||'';area.placeholder='Текст сообщения';
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const save=h('button','btn primary','Сохранить');save.type='button';
  save.onclick=async()=>{const body=area.value.trim();if(!body){toast('Сообщение не может быть пустым');return}
    save.disabled=true;save.textContent='Сохранение…';
    try{await api('/api/messages/'+m.id,{method:'PATCH',body:JSON.stringify({body})});closeActionSheet();await loadMessages(false);toast('Сообщение изменено')}
    catch(e){save.disabled=false;save.textContent='Сохранить';toast(e.message)}};
  actions.append(cancel,save);content.append(area,actions);area.focus();area.setSelectionRange(area.value.length,area.value.length);
}
const MAX_PARTICLE_GROUPS=4,PARTICLE_COUNT=80;
function deletionParticlesEnabled(){
  try{return localStorage.getItem('zero_delete_particles')!=='0'}catch(e){return true}
}
function removeParticleLayer(){document.querySelectorAll('.zero-particles').forEach(n=>n.remove())}
// Слой частиц лежит внутри прокручиваемого контейнера сообщений (position:absolute + overflow:hidden),
// поэтому не может выйти за его границы и перекрыть поле ввода. Высота слоя = высота содержимого чата.
function syncParticleLayer(){
  const box=$('messages'),layer=box&&box.querySelector(':scope>.zero-particles');
  if(!layer)return;
  const st=box.scrollTop;
  layer.style.height='0px';
  layer.style.height=box.scrollHeight+'px';
  box.scrollTop=st;
}
window.addEventListener('resize',syncParticleLayer);
if(typeof ResizeObserver!=='undefined')new ResizeObserver(syncParticleLayer).observe($('messages'));
function retireParticleGroup(g){
  if(g.classList.contains('leaving'))return;
  g.classList.add('leaving');
  // animationend всплывает от дочерних частиц — удаляем группу только по её собственной анимации ухода
  g.addEventListener('animationend',e=>{if(e.target===g&&e.animationName==='zeroGroupLeave')g.remove()});
  setTimeout(()=>g.remove(),1600);
}
function spawnParticleGroup(box,r){
  let layer=box.querySelector(':scope>.zero-particles');
  if(!layer){layer=h('div','zero-particles');layer.setAttribute('aria-hidden','true');box.append(layer)}
  syncParticleLayer();
  // Предыдущие группы плавно уходят вверх; новая остаётся
  layer.querySelectorAll(':scope>.zero-particle-group:not(.leaving)').forEach(retireParticleGroup);
  const bb=box.getBoundingClientRect();
  // координаты относительно содержимого контейнера (учитывают прокрутку)
  const cx=r.left-bb.left-box.clientLeft+box.scrollLeft+r.width/2;
  const cy=r.top-bb.top-box.clientTop+box.scrollTop+r.height/2;
  const group=h('div','zero-particle-group');
  const colors=['#c4a7ff','#9b7bff','#7c9cff','#ffffff','#e3d7ff'];
  for(let i=0;i<PARTICLE_COUNT;i++){
    const p=h('i','zero-particle');
    p.style.setProperty('--px',cx+'px');
    p.style.setProperty('--py',cy+'px');
    // цель — случайная точка по всей видимой области чата (но внутри #messages)
    const tx=12+Math.random()*Math.max(1,box.clientWidth-24);
    const ty=box.scrollTop+12+Math.random()*Math.max(1,box.clientHeight-24);
    p.style.setProperty('--dx',(tx-cx)+'px');
    p.style.setProperty('--dy',(ty-cy)+'px');
    p.style.setProperty('--sway',(-22+Math.random()*44)+'px');
    p.style.setProperty('--sz',(2.5+Math.random()*5)+'px');
    p.style.setProperty('--pc',colors[Math.floor(Math.random()*colors.length)]);
    p.style.setProperty('--round',Math.random()>.3?'50%':'2px');
    p.style.setProperty('--float',(2.8+Math.random()*3.2)+'s');
    group.append(p);
  }
  layer.append(group);
  // Ограничение числа групп: лишние (самые старые) убираем из DOM
  const groups=layer.querySelectorAll(':scope>.zero-particle-group');
  for(let i=0;i<groups.length-MAX_PARTICLE_GROUPS;i++)groups[i].remove();
}
// Сообщение: расширение -> быстрое сжатие -> плавное схлопывание места -> удаление из DOM.
function animateMessageRemoval(el,done){
  if(!el||!el.isConnected){if(done)done();return}
  const box=$('messages'),r=el.getBoundingClientRect();
  const deleteMotionOff=document.documentElement.classList.contains('zero-no-animations')||document.documentElement.classList.contains('zero-no-anim-message_delete');
  if(deletionParticlesEnabled()&&box.contains(el)&&!deleteMotionOff)spawnParticleGroup(box,r);
  let collapsing=false,finished=false;
  const finish=()=>{if(finished)return;finished=true;if(el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}el.remove();syncParticleLayer();if(done)done()};
  if(deleteMotionOff){finish();return}
  const collapse=()=>{
    if(collapsing)return;collapsing=true;
    if(!el.isConnected)return finish();
    const gap=parseFloat(getComputedStyle(box).rowGap)||0;
    el.style.height=el.offsetHeight+'px';el.style.overflow='hidden';
    void el.offsetHeight;
    el.style.transition='height .22s ease,padding .22s ease,margin-bottom .22s ease';
    el.style.height='0px';el.style.paddingTop='0px';el.style.paddingBottom='0px';el.style.marginBottom=(-gap)+'px';
    setTimeout(finish,280);
  };
  el.classList.add('deleting');
  // animationend всплывает от вложенных элементов (медиа, плеер) — реагируем только на анимацию самого сообщения
  el.addEventListener('animationend',e=>{if(e.target===el&&e.animationName==='zeroMessageDelete')collapse()});
  setTimeout(collapse,950);
}
function hideMessageForMe(m,el){
  hiddenMessages.push(String(m.id));
  try{localStorage.setItem('zero_hidden_messages',JSON.stringify([...new Set(hiddenMessages)]))}
  catch(e){toast('Не удалось сохранить скрытие на этом устройстве');return}
  animateMessageRemoval(el);toast('Сообщение удалено только у тебя');
}
async function deleteMessageForEveryone(m,el){
  try{
    await api('/api/messages/'+m.id,{method:'DELETE'});
    // перезагрузку списка делаем после анимации, иначе полный перерендер мгновенно удалит сообщение
    animateMessageRemoval(el,()=>{loadMessages(false).catch(()=>{})});loadChats().catch(()=>{});
    toast('Сообщение удалено у всех');
  }catch(e){toast(e.message)}
}
function setReplyTo(m,el){
  const sender=Number(m.sender_id)===Number(me.id)?'Вы':(selected?nm(selected):'Собеседник');
  const raw=String(m.body||'').trim();
  const quote=raw.slice(0,180)||(m.attachment?.kind==='image'?'Фотография':m.attachment?.kind==='audio'?'Голосовое сообщение':m.attachment?.kind==='video'?'Видео':'Вложение');
  replyingTo={sender,quote};
  $('replyBarName').textContent='Ответ: '+sender;
  $('replyBarText').textContent=quote;
  $('replyBar').classList.remove('hidden');
  $('message').focus();
  if(el){el.classList.remove('swipe-done');void el.offsetWidth;el.classList.add('swipe-done')}
}
function clearReply(){replyingTo=null;$('replyBar')?.classList.add('hidden')}
function renderMessageBody(m,el){
  const body=String(m.body||'');
  const match=body.match(/^↪ ([^:\n]{1,70}): ([^\n]*)\n\n([\s\S]*)$/);
  if(match){const q=h('div','msg-reply');q.append(h('b','',match[1]),h('span','',match[2]));el.append(q);if(match[3])el.append(h('div','t',match[3]));}
  else if(body)el.append(h('div','t',body));
}
function forwardMessage(m){
  const targets=(users||[]).filter(u=>Number(u.id)!==Number(me.id));
  if(!targets.length){toast('Нет доступных чатов для пересылки');return}
  openActionSheet('Переслать сообщение','Пока пересылается текст сообщения.',targets.map(u=>({icon:'send',label:nm(u),run:async()=>{
    try{await api('/api/messages',{method:'POST',body:JSON.stringify({receiver_id:u.id,body:m.body||''})});toast('Сообщение переслано');loadChats().catch(()=>{})}
    catch(e){toast('Не удалось переслать: '+e.message)}
  }})));
}
function messageMenu(m,el){
  const own=Number(m.sender_id)===Number(me.id);
  const items=[
    {icon:'reply',label:'Ответить',run:()=>setReplyTo(m,el)},
    {icon:'copy',label:'Копировать',run:()=>{const value=m.body||'';if(!value){toast('В сообщении нет текста');return}
      if(navigator.clipboard?.writeText)navigator.clipboard.writeText(value).then(()=>toast('Скопировано')).catch(()=>toast('Не удалось скопировать'));
      else{const tmp=h('textarea');tmp.value=value;document.body.append(tmp);tmp.select();try{document.execCommand('copy');toast('Скопировано')}catch(e){toast('Не удалось скопировать')}tmp.remove()}}},
    ...(m.body?[{icon:'send',label:'Переслать',run:()=>forwardMessage(m)}]:[]),
    ...(own?[{icon:'edit',label:'Изменить',run:()=>editMessage(m)}]:[]),
    ...(m.attachment?[{
      icon:m.attachment.kind==='image'?'image':'copy',
      label:m.attachment.kind==='image'?'Открыть фотографию':m.attachment.kind==='audio'?'Скачать голосовое':m.attachment.kind==='video'?'Скачать видео':'Скачать файл',
      run:async()=>{
        if(m.attachment.kind==='image'){
          const image=el.querySelector('.media-preview');if(image?.src)openImageViewer(image);else toast('Фотография ещё загружается');
          return;
        }
        try{const blob=await mediaFetch(m.attachment.id),url=URL.createObjectURL(blob),a=h('a');a.href=url;a.download=m.attachment.filename||'zero-file';a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}
        catch(e){toast(e.message)}
      }
    }]:[]),
    {separator:true},
    {icon:'trash-2',label:'Удалить у меня',danger:true,run:()=>showActionConfirm('Удалить у себя?','Сообщение исчезнет только из твоего чата на этом устройстве. У собеседника оно останется.','Удалить у меня',()=>hideMessageForMe(m,el))},
    ...(own?[{icon:'trash',label:'Удалить у всех',danger:true,run:()=>showActionConfirm('Удалить у всех?','Твоё сообщение будет удалено у тебя и у собеседника. Это действие нельзя отменить.','Удалить у всех',()=>deleteMessageForEveryone(m,el))}]:[])
  ];
  openActionSheet('Действия с сообщением',m.body||'Вложение',items);
}


function fmt(s){const d=new Date(String(s).replace(' ','T')+'Z');if(isNaN(d))return s;const t=d.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});return d.toDateString()===new Date().toDateString()?t:d.toLocaleDateString('ru-RU',{day:'numeric',month:'short'})+', '+t}
function toast(s){const t=$('toast');t.textContent=s;t.classList.add('show');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('show'),2400)}
const ANIMATION_GROUPS=['chat_selection','screen_transitions','tab_transitions','message_appearance','message_delete','windows','button_effects','branding','unread','loading','recording','media_playback'];
function animationConfig(){try{const v=myProf?.animations_config;if(typeof v==='string')return JSON.parse(v||'{}');return v&&typeof v==='object'?v:{}}catch(e){return {}}}
function animationBoxes(){return [...document.querySelectorAll('[data-animation]')];}
function readAnimationEditor(){return Object.fromEntries(animationBoxes().map(x=>[x.dataset.animation,!!x.checked]));}
function applyAnimationPreference(enabled,config){const root=document.documentElement,reduced=!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches),cfg=config||animationConfig(),all=enabled===false||enabled===0||enabled==='false'||ANIMATION_GROUPS.every(k=>!!cfg[k]);root.classList.toggle('zero-no-animations',all||reduced);for(const key of ANIMATION_GROUPS)root.classList.toggle('zero-no-anim-'+key,!all&&!reduced&&!!cfg[key]);}
function animationCount(){const boxes=animationBoxes(),n=boxes.filter(x=>x.checked).length,out=$('pfAnimationsCount'),master=$('pfAnimations');if(out)out.textContent=`(${n}/${boxes.length})`;if(master)master.checked=boxes.length>0&&n===boxes.length;}
function syncAnimationEditor(){const cfg=animationConfig(),boxes=animationBoxes(),disableAll=myProf?.animations_enabled===false||myProf?.animations_enabled===0||myProf?.animations_enabled==='false';boxes.forEach(x=>{x.checked=disableAll||!!cfg[x.dataset.animation]});animationCount();}
$('pfAnimationsExpand')?.addEventListener('click',()=>{const b=$('pfAnimationsExpand'),box=$('pfAnimationOptions'),open=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',String(open));box.classList.toggle('hidden',!open)});
$('pfAnimations')?.addEventListener('change',()=>{const checked=$('pfAnimations').checked;animationBoxes().forEach(x=>x.checked=checked);const cfg=readAnimationEditor();animationCount();applyAnimationPreference(!checked,cfg)});
animationBoxes().forEach(x=>x.addEventListener('change',()=>{const cfg=readAnimationEditor();animationCount();applyAnimationPreference(!$('pfAnimations').checked,cfg)}));
function applyReceiptReadColor(value){const color=/^#[0-9a-fA-F]{6}$/.test(String(value||''))?String(value):'#c6a8ff';document.documentElement.style.setProperty('--receipt-read-color',color);const picker=$('pfReceiptColor');if(picker&&picker.value!==color)picker.value=color;}
$('pfReceiptColor')?.addEventListener('input',e=>applyReceiptReadColor(e.target.value));
if(window.matchMedia){const motion=window.matchMedia('(prefers-reduced-motion: reduce)');motion.addEventListener?.('change',()=>applyAnimationPreference(myProf?.animations_enabled,myProf?.animations_config))}

async function api(url,opt={}){const hd={'Content-Type':'application/json'};if(token)hd.Authorization='Bearer '+token;let r;try{r=await fetch(url,{...opt,headers:hd})}catch(e){throw Error('Нет соединения с сервером')}
let d=await r.json().catch(()=>({error:'Ошибка сервера'}));if(!r.ok){if(r.status===401&&token&&!url.startsWith('/api/log'))logoutLocal();throw Error(d.error||'Ошибка')}return d}
const skUsers=n=>'<div class="person sk"><div class="av"></div><div class="lines"><i></i><i></i></div></div>'.repeat(n);
function animateAuthTabShards(fromTab,toTab){
 const tabs=$('tabs');
 tabs.querySelectorAll('.tab-shard-layer').forEach(n=>n.remove());
 if(document.documentElement.classList.contains('zero-no-animations')||(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches))return;
 tabs.classList.add('shard-transition');
 const layer=document.createElement('div');
 layer.className='tab-shard-layer';
 layer.setAttribute('aria-hidden','true');
 tabs.appendChild(layer);

 const base=tabs.getBoundingClientRect(),a=fromTab.getBoundingClientRect(),b=toTab.getBoundingClientRect();
 // A compact 4x2 layout: fewer, similarly sized glass pieces.
 const cols=4,rows=2,points=[];
 const label=fromTab.textContent.trim();
 const labelStyle=getComputedStyle(fromTab);
 for(let r=0;r<=rows;r++){
  points[r]=[];
  for(let c=0;c<=cols;c++){
   const edge=c===0||c===cols||r===0||r===rows;
   const jx=edge?0:(Math.random()-.5)*a.width*.045;
   const jy=edge?0:(Math.random()-.5)*a.height*.10;
   points[r][c]={x:c*a.width/cols+jx,y:r*a.height/rows+jy};
  }
 }
 const fragments=[];
 const scatterDistance=112;
 let index=0;
 for(let r=0;r<rows;r++){
  for(let c=0;c<cols;c++){
   const poly=[points[r][c],points[r][c+1],points[r+1][c+1],points[r+1][c]];
   const minX=Math.min(...poly.map(p=>p.x)),maxX=Math.max(...poly.map(p=>p.x));
   const minY=Math.min(...poly.map(p=>p.y)),maxY=Math.max(...poly.map(p=>p.y));
   const w=Math.max(2,maxX-minX),h=Math.max(2,maxY-minY);
   const el=document.createElement('i');
   el.className='tab-shard fly';
   el.style.left=(a.left-base.left+minX)+'px';
   el.style.top=(a.top-base.top+minY)+'px';
   el.style.width=w+'px';el.style.height=h+'px';
   const shape=poly.map(p=>`${((p.x-minX)/w*100).toFixed(2)}% ${((p.y-minY)/h*100).toFixed(2)}%`).join(',');
   el.style.setProperty('--shape',shape);

   // The same label is clipped by each fragment, so its letters break with the glass.
   const text=document.createElement('span');
   text.textContent=label;
   text.style.cssText=`position:absolute;left:${-minX}px;top:${-minY}px;width:${a.width}px;height:${a.height}px;display:flex;align-items:center;justify-content:center;white-space:nowrap;font-family:${labelStyle.fontFamily};font-size:${labelStyle.fontSize};font-weight:${labelStyle.fontWeight};letter-spacing:${labelStyle.letterSpacing};line-height:${labelStyle.lineHeight};color:#fff;text-shadow:0 1px 2px rgba(20,8,50,.42);`;
   el.appendChild(text);

   // Every shard travels the same radial distance away from the button centre.
   const cx=(minX+maxX)/2-a.width/2;
   const cy=(minY+maxY)/2-a.height/2;
   const angle=Math.atan2(cy,cx);
   const outwardX=Math.cos(angle)*scatterDistance;
   const outwardY=Math.sin(angle)*scatterDistance;
   const rotation=(index%2===0?1:-1)*(8+(index%3)*3);
   const tx=b.left-a.left,ty=b.top-a.top;
   el.style.setProperty('--dx',tx+'px');
   el.style.setProperty('--dy',ty+'px');
   el.style.setProperty('--liftx',outwardX.toFixed(2)+'px');
   el.style.setProperty('--lifty',outwardY.toFixed(2)+'px');
   el.style.setProperty('--liftz','54px');
   el.style.setProperty('--tilt',rotation+'deg');
   el.style.setProperty('--rx',(rotation*.7)+'deg');
   el.style.setProperty('--ry',(-rotation*.8)+'deg');
   layer.appendChild(el);
   fragments.push(el);
   index++;
  }
 }
 let ended=0,cleaned=false;
 const cleanup=()=>{if(cleaned)return;cleaned=true;layer.remove();tabs.classList.remove('shard-transition')};
 layer.addEventListener('animationend',e=>{
  if(e.target.classList.contains('tab-shard')){
   ended++;
   if(ended>=fragments.length)cleanup();
  }
 });
 window.setTimeout(cleanup,2250);
}
function mode(v){if(register===v)return;const fromTab=register?$('regTab'):$('loginTab'),toTab=v?$('regTab'):$('loginTab');animateAuthTabShards(fromTab,toTab);register=v;$('tabs').dataset.mode=v?'register':'login';$('loginTab').classList.toggle('active',!v);$('regTab').classList.toggle('active',v);$('authBtn').firstElementChild.textContent=v?'Создать аккаунт':'Войти';$('authTitle').textContent=v?'Создай аккаунт':'С возвращением';$('authSub').textContent=v?'Это займёт меньше минуты':'Войди, чтобы продолжить общение';$('password').autocomplete=v?'new-password':'current-password';$('error').textContent='';const f=$('authHead');f.classList.remove('swap');void f.offsetWidth;f.classList.add('swap');$('forgotLink').classList.toggle('hidden',v);$('regEmailBox').classList.toggle('hidden',!v);$('regEmail').required=v;$('username').maxLength=v?20:254;$('username').placeholder=v?'Придумай имя пользователя':'Имя пользователя или почта';$('usernameLabel').textContent=v?'Имя пользователя':'Имя или почта'}
$('loginTab').onclick=()=>mode(false);$('regTab').onclick=()=>mode(true);
$('actionClose').onclick=closeActionSheet;
$('actionOverlay').addEventListener('click',e=>{if(e.target===$('actionOverlay'))closeActionSheet()});
addEventListener('keydown',e=>{if(e.key==='Escape')closeActionSheet()});

$('authForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('authBtn');b.classList.add('loading');$('error').textContent='';
try{if(register){await startSignup();return}let d=await api('/api/login',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value})});token=d.token;me=d.user;localStorage.setItem('nx_token',token);localStorage.setItem('nx_user',JSON.stringify(me));$('password').value='';await enter()}catch(x){$('error').textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
async function enter(){$('auth').classList.add('hidden');const sh=$('shell');sh.classList.remove('hidden');sh.classList.remove('view-in');void sh.offsetWidth;sh.classList.add('view-in');$('users').innerHTML=skUsers(5);paintMe();
try{await Promise.all([loadUsers(),loadChats(),loadMe()]);await heartbeat();await initNotifications();setTab(chats.length?'chats':'users')}catch(e){toast(e.message);logoutLocal();return}
initChatDateNavigator();if(timer)clearInterval(timer);timer=setInterval(()=>{if(document.hidden)return;tick++;if(tick%5===0)heartbeat().catch(()=>{});pollNotifications();if(selected){loadMessages(true).catch(()=>{});if(!selected.isSaved)pollTyping().catch(()=>{})}if(tick%5===0)loadUsers().catch(()=>{});if(tick%3===0)loadChats().catch(()=>{})},3000)}
async function loadMe(){myProf=(await api('/api/profile/'+me.id)).profile;applyAnimationPreference(myProf.animations_enabled,myProf.animations_config);applyReceiptReadColor(myProf.receipt_read_color);paintMe()}
async function heartbeat(){const d=await api('/api/presence',{method:'POST'});if(myProf){myProf.last_seen=d.last_seen;myProf.is_online=true}if(curProf&&curProf.id===me?.id){curProf.last_seen=d.last_seen;curProf.is_online=true;const chip=$('profBody').querySelector('.presence-chip');if(chip){const dot=chip.querySelector('.presence-dot'),label=chip.querySelector('span:last-child');if(dot){dot.classList.remove('offline');dot.classList.add('online');dot.style.background=myProf.online_color||'#62dfa0';dot.style.color=myProf.online_color||'#62dfa0'}if(label)label.textContent=myProf.online_text||'В сети'}}}
function paintMe(){const u=myProf||me;paint($('meAv'),u);$('meName').textContent=nm(u);$('meSub').textContent='@'+me.username}
async function loadUsers(){if(usersLoadBusy)return;usersLoadBusy=true;try{const d=await api('/api/users'),sig=JSON.stringify(d.users);users=d.users;if(selected){const f=users.find(x=>x.id===selected.id);if(f){selected=f;headFill()}}if(sig!==usersSig){usersSig=sig;renderUsers()}}finally{usersLoadBusy=false}}
async function loadChats(){if(chatsLoadBusy)return;chatsLoadBusy=true;try{const d=await api('/api/chats'),sig=JSON.stringify(d.chats);chats=[...d.chats,savedUser()];if(sig!==chatsSig){chatsSig=sig;if(tab==='chats')renderUsers()}}finally{chatsLoadBusy=false}}
function setTab(t){tab=t;$('tabChats').classList.toggle('active',t==='chats');$('tabUsers').classList.toggle('active',t==='users');renderUsers()}
$('tabChats').onclick=()=>setTab('chats');$('tabUsers').onclick=()=>setTab('users');
function renderUsers(){const box=$('users'),q=$('q').value.trim().toLowerCase(),src=tab==='chats'?chats:users;box.innerHTML='';
if(tab==='chats'&&!src.length)src.push(savedUser());if(!src.length){box.innerHTML='<div class="note">'+ic('chat')+'<b>Пока здесь пусто</b><span>Другие пользователи появятся после регистрации</span></div>';return}
const list=src.filter(u=>(u.username+' '+(u.display_name||'')+' '+(contactPrefs[u.id]?.name||'')).toLowerCase().includes(q));
if(!list.length){box.innerHTML='<div class="note"><b>Никого не найдено</b><span>Попробуй другое имя</span></div>';return}
list.forEach(u=>{const unread=Number(u.unread_count||0),el=h('button','person'+(selected&&selected.id===u.id?' active':'')+(unread?' unread':''));if(unread)el.style.setProperty('--unread-speed',Math.max(.28,.78-Math.min(unread,12)*.045)+'s');const av=h('div','av');if(u.isSaved){av.classList.add('saved-avatar');av.innerHTML='<span class="saved-shape" aria-hidden="true"></span>'}else paint(av,u);const t=h('div','pt');const sub=u.isSaved?'Личные заметки и файлы':tab==='chats'?(u.last_sender===me.id?'Вы: ':'')+u.last_body:(u.isSaved?'':presenceInfo(u).text||'@'+u.username);t.append(h('b','',nm(u)),h('span','',sub));el.append(av,t);if(unread)el.append(h('span','unread-badge',unread>99?'99+':String(unread)));el.onclick=()=>openUser(u);box.append(el)})}
$('q').oninput=renderUsers;
let typingSentAt=0,typingPollBusy=false;
async function sendTyping(){if(!selected||selected.isSaved||Date.now()-typingSentAt<1800)return;typingSentAt=Date.now();try{await api('/api/typing/'+selected.id,{method:'POST'})}catch(e){}}
async function pollTyping(){if(!selected||selected.isSaved||typingPollBusy)return;typingPollBusy=true;const id=selected.id;try{const d=await api('/api/typing/'+id);if(selected&&selected.id===id){$('chatSt').textContent=d.typing?'печатает…':(presenceInfo(selected).text||'@'+selected.username);$('chatSt').classList.toggle('chat-typing',!!d.typing)}}catch(e){}finally{typingPollBusy=false}}
$('message').addEventListener('input',()=>{if($('message').value.trim())sendTyping()});
function headFill(){$('chatName').textContent=nm(selected);if(selected.isSaved){$('chatSt').textContent='Только вы'}else{const ps=presenceInfo(selected);$('chatSt').textContent=ps.text||'@'+selected.username;$('chatSt').style.color='var(--tx)';$('chatSt').style.opacity='0.9'}if(selected.isSaved){$('peerAv').classList.add('saved-avatar');$('peerAv').innerHTML='<span class="saved-shape" aria-hidden="true"></span>'}else{$('peerAv').classList.remove('saved-avatar');paint($('peerAv'),selected)}}
function openUser(u){removeParticleLayer();messageLoadSeq++;selected=u;lastId=-1;$('empty').classList.add('hidden');const dl=$('dialog');dl.classList.remove('hidden','in');void dl.offsetWidth;dl.classList.add('in');$('shell').classList.add('chat-open');headFill();
$('messages').innerHTML='<div class="sk-msg"></div><div class="sk-msg b"></div><div class="sk-msg"></div>';renderUsers();
if(!(history.state&&history.state.chat))history.pushState({chat:1},'');
loadMessages().catch(x=>toast(x.message));if(matchMedia('(hover:hover)').matches)$('message').focus()}
function closeChat(){messageLoadSeq++;selected=null;$('dialog').classList.add('hidden');$('empty').classList.remove('hidden');$('shell').classList.remove('chat-open');renderUsers()}
addEventListener('popstate',()=>{if(selected)closeChat()});
$('back').onclick=()=>{if(history.state&&history.state.chat)history.back();else closeChat()};$('peerBtn').oncontextmenu=e=>{e.preventDefault();if(selected)contactMenu(selected)};$('peerBtn').ondblclick=()=>{if(selected)contactMenu(selected)};
function fileSize(n){if(n<1024)return n+' Б';if(n<1048576)return (n/1024).toFixed(1)+' КБ';return (n/1048576).toFixed(1)+' МБ'}
function mediaFetch(id){return fetch('/api/media/'+id,{headers:token?{Authorization:'Bearer '+token}:{}}).then(r=>{if(!r.ok)throw Error('Файл недоступен');return r.blob()})}
function openImageViewer(img){
  const images=[...$('messages').querySelectorAll('.media-preview:not(.local-preview)')].filter(x=>x.src);
  let index=Math.max(0,images.indexOf(img));
  const wrap=h('div','image-viewer'),photo=h('img');photo.alt=img.alt||'Изображение';
  const tools=h('div','image-viewer-tools'),left=h('div'),right=h('div');
  const close=h('button','','✕'),zoom=h('button','','＋'),download=h('button','','↓');
  close.type=zoom.type=download.type='button';
  left.append(close);right.append(zoom,download);tools.append(left,right);
  const caption=h('div','image-viewer-caption','Нажми на фото, чтобы увеличить');
  function show(){photo.src=images[index]?.src||img.src;photo.alt=images[index]?.alt||'Изображение';caption.textContent=(index+1)+' / '+images.length}
  close.onclick=()=>wrap.remove();
  zoom.onclick=()=>{wrap.classList.toggle('zoomed');zoom.textContent=wrap.classList.contains('zoomed')?'−':'＋'};
  photo.onclick=()=>zoom.click();
  download.onclick=()=>{const a=h('a');a.href=photo.src;a.download='zero-image';a.click()};
  wrap.addEventListener('click',e=>{if(e.target===wrap)wrap.remove()});
  wrap.addEventListener('keydown',e=>{if(e.key==='Escape')wrap.remove();if(e.key==='ArrowRight'&&index<images.length-1){index++;show()}if(e.key==='ArrowLeft'&&index>0){index--;show()}});
  show();wrap.append(tools,photo,caption);document.body.append(wrap);close.focus();
}
const VOICE_ICONS={
  play:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true"><path fill="currentColor" d="M7 5.2v13.6a1 1 0 0 0 1.5.86l10.6-6.8a1 1 0 0 0 0-1.72L8.5 4.34A1 1 0 0 0 7 5.2z"/></svg>',
  pause:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.4" fill="currentColor"/><rect x="13.5" y="5" width="4" height="14" rx="1.4" fill="currentColor"/></svg>',
  down:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7 11l5 5 5-5"/><path d="M5 20h14"/></svg>'
};
function renderVoicePlayer(attachment,el){
  const player=h('div','voice-player'),audio=h('audio');audio.preload='metadata';audio.hidden=true;
  const play=h('button','voice-play');play.innerHTML=VOICE_ICONS.play;play.type='button';play.setAttribute('aria-label','Воспроизвести голосовое');
  const main=h('div','voice-player-main'),wave=h('div','voice-player-wave'),meta=h('div','voice-player-meta');
  const current=h('span','','0:00'),duration=h('span','','—:—');meta.append(current,duration);
  const dl=h('button','voice-download');dl.innerHTML=VOICE_ICONS.down;dl.type='button';dl.title='Скачать голосовое';
  main.append(wave,meta);player.append(play,main,dl,audio);el.append(player);
  let objectUrl='';
  const bars=Array.from({length:42},()=>{const b=h('i');wave.append(b);return b});
  function stamp(v){if(!Number.isFinite(v))return '0:00';return Math.floor(v/60)+':'+String(Math.floor(v%60)).padStart(2,'0')}
  mediaFetch(attachment.id).then(async blob=>{
    objectUrl=URL.createObjectURL(blob);audio.src=objectUrl;audio.load();
    try{
      const AC=window.AudioContext||window.webkitAudioContext;
      if(AC){const ctx=new AC(),buf=await ctx.decodeAudioData(await blob.arrayBuffer()),data=buf.getChannelData(0),step=Math.max(1,Math.floor(data.length/bars.length));
        // средняя громкость каждого отрезка, нормализованная по самому громкому: ровная и читаемая волна
        const lv=bars.map((b,i)=>{let sum=0,n=0;for(let j=i*step;j<Math.min(data.length,(i+1)*step);j+=Math.max(1,Math.floor(step/20))){sum+=Math.abs(data[j]);n++}return n?sum/n:0});
        const top=Math.max(...lv,.0001);
        bars.forEach((b,i)=>{b.style.height=Math.round(5+Math.pow(lv[i]/top,.7)*21)+'px'});ctx.close()}
    }catch(e){bars.forEach((b,i)=>b.style.height=Math.round(6+(Math.abs(Math.sin(i*.55))*.6+Math.abs(Math.sin(i*1.3))*.4)*18)+'px')}
  }).catch(()=>{play.disabled=true;play.textContent='!';play.title='Файл недоступен';wave.innerHTML='';wave.style.height='30px';wave.textContent='Голосовое сообщение недоступно';wave.style.fontSize='12px';wave.style.color='rgba(255,255,255,.78)';duration.textContent='—:—';player.classList.add('voice-unavailable')});
  audio.onloadedmetadata=()=>{duration.textContent=stamp(audio.duration)};
  audio.ontimeupdate=()=>{current.textContent=stamp(audio.currentTime);const pct=audio.duration?audio.currentTime/audio.duration:0;bars.forEach((b,i)=>b.classList.toggle('played',i/bars.length<=pct))};
  const setPlay=on=>{play.innerHTML=on?VOICE_ICONS.pause:VOICE_ICONS.play;player.classList.toggle('playing',on)};
  audio.onplay=()=>setPlay(true);audio.onpause=()=>setPlay(false);
  audio.onended=()=>{setPlay(false);audio.currentTime=0};
  play.onclick=async()=>{if(audio.paused){try{await audio.play()}catch(e){toast('Не удалось воспроизвести аудио')}}else{audio.pause()}};
  wave.onclick=e=>{if(!audio.duration)return;const r=wave.getBoundingClientRect();audio.currentTime=Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))*audio.duration};
  dl.onclick=()=>{if(!objectUrl)return;const a=h('a');a.href=objectUrl;a.download=attachment.filename||'voice-message';a.click()};
}
function renderAttachment(msg,el){
  const a=msg.attachment;if(!a)return;
  el.dataset.attachmentId=String(a.id); // чтобы фоновое обновление не рисовало вложение второй раз
  if(a.kind==='image'){
    const wrap=h('div','media-wrap'),img=h('img','media-preview');img.alt=a.filename||'Изображение';img.loading='lazy';img.classList.add('uploading');
    const showError=()=>{img.remove();const err=h('div','media-error');err.append(h('span','media-error-icon','▧'),h('span','','Фото не удалось загрузить'));const retry=h('button','','Повторить');retry.type='button';retry.onclick=()=>{err.remove();wrap.append(img);img.classList.add('uploading');loadImage()};err.append(retry);wrap.append(err)};
    const loadImage=()=>mediaFetch(a.id).then(b=>{const u=URL.createObjectURL(b);img.onload=()=>{img.classList.remove('uploading');img.onclick=()=>openImageViewer(img)};img.onerror=()=>{URL.revokeObjectURL(u);showError()};img.src=u}).catch(showError);
    wrap.append(img);el.append(wrap);loadImage();
  }else if(a.kind==='video'){
    const isCircle=/^circle-/.test(a.filename||'');
    if(isCircle){const wrap=h('div','circle-message'),v=h('video'),play=h('button','circle-play','▶');v.preload='metadata';v.playsInline=true;play.type='button';play.setAttribute('aria-label','Воспроизвести видеосообщение');play.onclick=async()=>{if(v.paused){try{await v.play()}catch(e){toast('Не удалось воспроизвести видео')}}else v.pause()};v.onplay=()=>play.textContent='Ⅱ';v.onpause=()=>play.textContent='▶';v.onended=()=>play.textContent='▶';mediaFetch(a.id).then(b=>{v.src=URL.createObjectURL(b)}).catch(()=>{play.textContent='!'});wrap.append(v,play);el.append(wrap)}
    else{const v=h('video','media-video');v.controls=true;v.preload='metadata';v.playsInline=true;v.classList.add('uploading');mediaFetch(a.id).then(b=>{v.src=URL.createObjectURL(b);v.classList.remove('uploading')}).catch(()=>{});el.append(v)}
  }else if(a.kind==='audio'){renderVoicePlayer(a,el)}
  else{
    const card=h('div','file-card');card.append(h('div','av','▤'));const info=h('div');
    const link=h('a','',a.filename||'Файл');link.href='#';
    link.onclick=async ev=>{ev.preventDefault();try{const blob=await mediaFetch(a.id),u=URL.createObjectURL(blob),dl=h('a');dl.href=u;dl.download=a.filename||'file';dl.click();setTimeout(()=>URL.revokeObjectURL(u),60000)}catch(e){toast(e.message)}};
    info.append(link,h('div','file-meta',fileSize(a.size||0)));card.append(info);el.append(card);
  }
}

function bindMessageActions(el,m){
  if(el._actionsBound)return;el._actionsBound=true;
  el.oncontextmenu=ev=>{ev.preventDefault();messageMenu(m,el)};
  el.ondblclick=ev=>{ev.preventDefault();messageMenu(m,el)};
  let hold=null,startX=0,startY=0,lastX=0,lastY=0,gesture=false,longPressed=false;
  el.addEventListener('touchstart',ev=>{
    const t=ev.touches[0];if(!t)return;
    startX=lastX=t.clientX;startY=lastY=t.clientY;gesture=true;longPressed=false;
    hold=setTimeout(()=>{hold=null;longPressed=true;gesture=false;messageMenu(m,el)},520);
  },{passive:true});
  el.addEventListener('touchmove',ev=>{
    if(!gesture)return;const t=ev.touches[0];if(!t)return;lastX=t.clientX;lastY=t.clientY;
    const dx=lastX-startX,dy=lastY-startY;
    if(Math.abs(dx)>12||Math.abs(dy)>12){if(hold){clearTimeout(hold);hold=null}}
    if(dx>8&&Math.abs(dx)>Math.abs(dy)*1.25){el.style.transform='translateX('+Math.min(48,dx*.32)+'px)';el.classList.add('swipe-hint')}
    else{el.style.transform='';el.classList.remove('swipe-hint')}
  },{passive:true});
  const finish=()=>{
    if(hold){clearTimeout(hold);hold=null}
    if(gesture&&!longPressed){const dx=lastX-startX,dy=lastY-startY;if(dx>68&&Math.abs(dy)<48){setReplyTo(m,el)}}
    gesture=false;el.style.transform='';el.classList.remove('swipe-hint');
  };
  ['touchend','touchcancel'].forEach(name=>el.addEventListener(name,finish,{passive:true}));
}


function parseMessageDate(value){
 const raw=String(value||'').trim();if(!raw)return null;
 const normalized=/[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)?raw.replace(' ','T').replace(/([+-]\d{2})$/,'$1:00'):raw.replace(' ','T')+'Z';
 const d=new Date(normalized);return Number.isNaN(d.getTime())?null:d;
}
function dateKey(d){return d?d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'):''}
function dateLabel(d){
 if(!d)return 'Без даты';
 const today=new Date(),yesterday=new Date();yesterday.setDate(today.getDate()-1);
 if(dateKey(d)===dateKey(today))return 'Сегодня';
 if(dateKey(d)===dateKey(yesterday))return 'Вчера';
 return d.toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
}
function monthKey(d){return d?d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0'):''}
function monthLabel(d){return d?d.toLocaleDateString('ru-RU',{month:'long',year:'numeric'}):'История'}
function syncMessageDateSeparators(box){
 const old=box.querySelectorAll('.chat-day-divider');old.forEach(x=>x.remove());
 const msgs=[...box.querySelectorAll('.msg')];
 let previous='';
 msgs.forEach(el=>{
   const d=parseMessageDate(el.dataset.createdAt||'');
   const key=dateKey(d);
   if(key&&key!==previous){
     const divider=h('div','chat-day-divider',dateLabel(d));
     divider.dataset.dateKey=key;
     el.before(divider);
   }
   if(key)previous=key;
 });
 updateChatDateNavigator(box);
}
function updateChatDateNavigator(box){
 const wrap=$('chatDateFloat'),label=$('chatDateLabel'),menu=$('chatDateMenu');
 if(!wrap||!label||!menu)return;
 const msgs=[...box.querySelectorAll('.msg[data-created-at]')];
 if(!msgs.length){wrap.classList.add('hidden');menu.classList.add('hidden');wrap.classList.remove('open');return}
 wrap.classList.remove('hidden');
 const boxRect=box.getBoundingClientRect();
 let active=msgs.find(el=>el.getBoundingClientRect().bottom>=boxRect.top+54)||msgs[msgs.length-1];
 const activeDate=parseMessageDate(active.dataset.createdAt);
 label.textContent=monthLabel(activeDate);
 const groups=new Map();
 msgs.forEach(el=>{
   const d=parseMessageDate(el.dataset.createdAt);if(!d)return;
   const k=monthKey(d);if(!groups.has(k))groups.set(k,{date:d,el,count:0});
   groups.get(k).count++;
 });
 const ordered=[...groups.entries()].reverse();
 const activeMonth=monthKey(activeDate);
 menu.innerHTML='';
 ordered.forEach(([key,item])=>{
   const b=h('button',key===activeMonth?'active':'');
   const name=h('span','',monthLabel(item.date));
   const count=h('small','',item.count+' сообщ.');
   b.append(name,count);
   b.onclick=()=>{
     item.el.scrollIntoView({behavior:'smooth',block:'start'});
     menu.classList.add('hidden');wrap.classList.remove('open');
     label.textContent=monthLabel(item.date);
   };
   menu.append(b);
 });
}
function initChatDateNavigator(){
 const box=$('messages'),wrap=$('chatDateFloat'),trigger=$('chatDateTrigger'),menu=$('chatDateMenu');
 if(!box||!wrap||!trigger||!menu||wrap.dataset.ready)return;
 wrap.dataset.ready='1';
 trigger.onclick=()=>{const open=menu.classList.contains('hidden');menu.classList.toggle('hidden',!open);wrap.classList.toggle('open',open)};
 box.addEventListener('scroll',()=>{if(!menu.classList.contains('hidden'))return;updateChatDateNavigator(box)},{passive:true});
 document.addEventListener('click',e=>{if(!wrap.contains(e.target)){menu.classList.add('hidden');wrap.classList.remove('open')}});
}

async function loadMessages(silent=false){if(messageLoadBusy){messageLoadQueued=true;if(!silent)messageLoadQueuedSilent=false;return}const sel=selected;if(!sel)return;messageLoadBusy=true;
 try{
 const seq=++messageLoadSeq;
 const d=await api('/api/messages/'+sel.id);if(!selected||selected.id!==sel.id||seq!==messageLoadSeq)return;
 const box=$('messages'),ms=d.messages.filter(m=>!hiddenMessages.includes(String(m.id))),newest=ms.length?ms[ms.length-1].id:0,prev=lastId,bottom=box.scrollHeight-box.scrollTop-box.clientHeight<120;
 // Initial load renders the history. Refreshes append only unseen IDs and update receipts.
 if(prev<0||!silent){
   // Слой частиц остаётся в DOM (при пересоздании анимации перезапускались бы) — убираем всё остальное
   [...box.children].forEach(c=>{if(!c.classList.contains('zero-particles')&&c.id!=='chatDateFloat'){if(c.dataset?.localPreviewUrl){URL.revokeObjectURL(c.dataset.localPreviewUrl);delete c.dataset.localPreviewUrl}c.remove()}});
   if(!ms.length)box.insertAdjacentHTML('afterbegin','<div class="note" style="margin:auto">'+ic('chat')+'<b>Здесь пока тихо</b><span>Напиши первое сообщение</span></div>');
   ms.forEach(m=>{const own=m.sender_id===me.id,el=h('div','msg'+(own?' mine':''));el.dataset.messageId=String(m.id);el.dataset.createdAt=m.created_at||'';if(m.client_id)el.dataset.clientId=m.client_id;renderMessageBody(m,el);renderAttachment(m,el);const tm=h('div','tm',fmt(m.created_at));if(own){const rc=h('span','receipt'+(m.read_at?' read':''),m.read_at?'✓✓':m.delivered_at?'✓✓':'✓');rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено';tm.append(rc)}el.append(tm);bindMessageActions(el,m);box.append(el)});
 }else{
   const note=box.querySelector('.note');if(note&&ms.length)note.remove();
   ms.forEach(m=>{const own=m.sender_id===me.id,key=String(m.id);let el=box.querySelector('.msg[data-message-id="'+key+'"]');
     if(!el&&m.client_id)el=box.querySelector('.msg[data-client-id="'+m.client_id+'"]');
     if(!el){el=h('div','msg'+(own?' mine':'')+' new');el.dataset.messageId=key;el.dataset.createdAt=m.created_at||'';renderMessageBody(m,el);renderAttachment(m,el);const tm=h('div','tm',fmt(m.created_at));if(own){const rc=h('span','receipt'+(m.read_at?' read':''),m.read_at?'✓✓':m.delivered_at?'✓✓':'✓');rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено';tm.append(rc)}el.append(tm);bindMessageActions(el,m);box.append(el)}
     else {el.dataset.messageId=key;el.dataset.createdAt=m.created_at||el.dataset.createdAt||'';el.dataset.clientId=m.client_id||el.dataset.clientId;el.classList.remove('pending','failed');bindMessageActions(el,m);if(m.attachment&&!el.dataset.attachmentId){el.querySelector('.local-preview')?.remove();el.querySelector('.file-card')?.remove();renderAttachment(m,el);el.dataset.attachmentId=String(m.attachment.id)}const retry=el.querySelector('.retry');if(retry)retry.remove();const tm=el.querySelector('.tm');if(tm)tm.textContent=fmt(m.created_at);if(own){let rc=el.querySelector('.receipt');if(!rc){rc=h('span','receipt');tm.append(rc)}rc.classList.toggle('read',!!m.read_at);rc.textContent=m.read_at||m.delivered_at?'✓✓':'✓';rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено'}}
   });
 }
 syncMessageDateSeparators(box);
 if(prev<0||!silent)syncParticleLayer();
 lastId=Math.max(lastId,newest);
 // Mark read only when the loaded window contains unread incoming messages.
 if(ms.some(m=>m.sender_id!==me.id&&!m.read_at)){try{await api('/api/messages/'+sel.id+'/read',{method:'POST'});if(!selected||selected.id!==sel.id||seq!==messageLoadSeq)return}catch(e){}}
 if(prev<0||bottom)box.scrollTop=box.scrollHeight;
 }finally{messageLoadBusy=false;if(messageLoadQueued){const nextSilent=messageLoadQueuedSilent;messageLoadQueued=false;messageLoadQueuedSilent=true;loadMessages(nextSilent).catch(()=>{})}else if(selected&&selected.id!==sel.id)loadMessages(false).catch(()=>{})}
}
$('sendBtn').onmousedown=e=>e.preventDefault();$('replyCancel').onclick=clearReply;
async function sendPending(receiver,body,clientId,el){
  el.classList.remove('failed');el.classList.add('pending');
  const retry=el.querySelector('.retry');if(retry)retry.remove();
  const tm=el.querySelector('.tm');if(tm)tm.textContent='Отправляется…';
  try{
    const result=await api('/api/messages',{method:'POST',body:JSON.stringify({receiver_id:Number(receiver),body,client_id:clientId})});
    if(!result.message||!result.message.id)throw Error('Сервер не подтвердил сохранение сообщения');
    el.dataset.messageId=String(result.message.id);
    el.classList.remove('pending','failed');
    if(tm)tm.textContent=fmt(result.message.created_at)+' ✓';
    if(selected&&Number(selected.id)===Number(receiver))await loadMessages(true);
    loadChats().catch(()=>{});
  }catch(err){
    el.classList.remove('pending');el.classList.add('failed');
    if(tm)tm.textContent='Не отправлено';
    let rb=el.querySelector('.retry');
    if(!rb){rb=h('button','retry','Повторить');rb.type='button';rb.onclick=()=>sendPending(receiver,body,clientId,el);el.append(rb)}
    toast(err.message)
  }
}
$('sendForm').onsubmit=e=>{e.preventDefault();if(!selected)return;if(selected.blocked_by_me||selected.blocked_me){toast('Переписка заблокирована');return}const input=$('message'),textBody=input.value.trim(),receiver=selected.id;if(!textBody)return;const body=replyingTo?'↪ '+replyingTo.sender+': '+replyingTo.quote.replace(/[\r\n]+/g,' ')+'\n\n'+textBody:textBody;input.value='';clearReply();const b=$('sendBtn');b.classList.remove('pop');void b.offsetWidth;b.classList.add('pop');const clientId=cid(),box=$('messages'),el=h('div','msg mine pending');el.dataset.clientId=clientId;el.dataset.createdAt=new Date().toISOString();renderMessageBody({body},el);el.append(h('div','tm','Отправляется…'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;sendPending(receiver,body,clientId,el)};
$('fileBtn').onclick=()=>selected&&$('fileInput').click();

// Emoji picker — viewport-safe popover, preserving the input selection/caret.
(()=>{
 const btn=$('emojiBtn'),picker=$('emojiPicker'),input=$('message');let savedStart=0,savedEnd=0;
 const emojis='😀 😃 😄 😁 😆 😅 😂 🙂 🙃 😉 😊 😍 🥰 😎 🤔 🥳 😭 😡 🤯 🫡 👍 👎 👏 🙌 🤝 ❤️ 🧡 💛 💚 💙 💜 🖤 🤍 💔 🔥 ✨ ⭐ 🎉 🎂 🥺 😴 🤗 🤩 😇 😈 💀 🤣 😋 😘 🫶 💯 🚀'.split(' ');
 const place=()=>{const r=btn.getBoundingClientRect(),pad=10,w=Math.min(340,innerWidth-pad*2),hh=Math.min(440,innerHeight*.52,innerHeight-24);picker.style.width=w+'px';picker.style.maxHeight=hh+'px';const below=innerHeight-r.bottom,top0=below>=Math.min(hh,220)?r.bottom+8:r.top-hh-8;picker.style.top=Math.max(8,Math.min(top0,innerHeight-hh-8))+'px';picker.style.left=Math.max(8,Math.min(r.right-w,innerWidth-w-8))+'px';picker.style.right='auto';picker.style.bottom='auto'};
 emojis.forEach(e=>{const b=h('button','',e);b.type='button';b.onclick=()=>{const a=Math.min(savedStart,input.value.length),z=Math.min(savedEnd,input.value.length);input.value=input.value.slice(0,a)+e+input.value.slice(z);input.focus();const p=a+e.length;input.setSelectionRange(p,p);savedStart=savedEnd=p;picker.classList.add('hidden');input.dispatchEvent(new Event('input',{bubbles:true}))};picker.append(b)});
 btn.onclick=e=>{e.preventDefault();savedStart=input.selectionStart??input.value.length;savedEnd=input.selectionEnd??savedStart;const open=picker.classList.contains('hidden');picker.classList.toggle('hidden',!open);if(open)place()};
 ['keyup','click','select'].forEach(ev=>input.addEventListener(ev,()=>{savedStart=input.selectionStart??input.value.length;savedEnd=input.selectionEnd??savedStart}));
 addEventListener('resize',()=>{if(!picker.classList.contains('hidden'))place()});
 if(window.visualViewport){visualViewport.addEventListener('resize',()=>{if(!picker.classList.contains('hidden'))place()});visualViewport.addEventListener('scroll',()=>{if(!picker.classList.contains('hidden'))place()})}
 document.addEventListener('click',e=>{if(!picker.contains(e.target)&&e.target!==btn)picker.classList.add('hidden')});
})();

// ZERO circular video notes: one camera stream, stable recorder stream and explicit preview-before-send.
(()=>{
 let stream=null,rec=null,chunks=[],blob=null,recordStarted=0,tick=null,objectUrl='',facing='environment',starting=false;
 let audioTrack=null,canvas=null,canvasStream=null,recorderStream=null,drawFrame=0;
 const btn=$('circleBtn'),overlay=$('circlePreview'),video=$('circlePreviewVideo'),timer=$('circleTimer');
 const stopClock=()=>{if(tick){clearInterval(tick);tick=null}};
 const stopCamera=()=>{if(stream){stream.getVideoTracks().forEach(t=>{t.onended=null;t.stop()});stream=null}};
 const stopCapture=()=>{
  stopCamera();
  if(audioTrack){audioTrack.stop();audioTrack=null}
  if(canvasStream){canvasStream.getTracks().forEach(t=>t.stop());canvasStream=null}
  if(drawFrame){cancelAnimationFrame(drawFrame);drawFrame=0}
  recorderStream=null;canvas=null;
 };
 const releasePreview=()=>{video.pause();video.srcObject=null;video.removeAttribute('src');video.load();if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=''}};
 const resetButton=()=>{btn.classList.remove('recording');btn.textContent='●';btn.title='Записать видеосообщение';btn.setAttribute('aria-label','Записать видеосообщение')};
 const resetUI=()=>{$('circleStop').classList.add('hidden');$('circleSwitch').classList.add('hidden');$('circleRetake').classList.add('hidden');$('circleSend').classList.add('hidden');$('circleRecDot').classList.add('hidden');$('circleCameraWrap').classList.remove('is-recording')};
 const clearTake=()=>{blob=null;chunks=[];releasePreview()};
 const hide=()=>overlay.classList.add('hidden');
 const clock=()=>{const n=Math.min(30,Math.floor((Date.now()-recordStarted)/1000));return '00:'+String(n).padStart(2,'0')};
 const drawCamera=()=>{
  if(!canvas||!video||!video.videoWidth||!video.videoHeight){drawFrame=requestAnimationFrame(drawCamera);return}
  const ctx=canvas.getContext('2d');const w=canvas.width,h=canvas.height,scale=Math.max(w/video.videoWidth,h/video.videoHeight),sw=w/scale,sh=h/scale,sx=(video.videoWidth-sw)/2,sy=(video.videoHeight-sh)/2;
  try{ctx.drawImage(video,sx,sy,sw,sh,0,0,w,h)}catch(e){}
  drawFrame=requestAnimationFrame(drawCamera);
 };
 const finish=()=>{
  stopClock();stopCapture();resetButton();
  const type=rec?.mimeType||'video/webm';blob=new Blob(chunks,{type});chunks=[];rec=null;
  if(blob.size<3000){toast('Запись слишком короткая');clearTake();hide();resetUI();return}
  if(blob.size>20*1024*1024){toast('Кружочек больше 20 МБ');clearTake();hide();resetUI();return}
  if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=URL.createObjectURL(blob);
  video.srcObject=null;video.src=objectUrl;video.muted=false;video.controls=true;video.loop=false;video.currentTime=0;
  $('circleTitle').textContent='Предпросмотр';timer.textContent=clock();$('circleCameraWrap').classList.remove('is-recording');$('circleRecDot').classList.add('hidden');$('circleStop').classList.add('hidden');$('circleSwitch').classList.add('hidden');$('circleRetake').classList.remove('hidden');$('circleSend').classList.remove('hidden');$('circleCancel').textContent='Удалить';video.play().catch(()=>{});overlay.classList.remove('hidden');
 };
 const stopRecording=()=>{if(rec&&rec.state==='recording'){try{rec.stop()}catch(e){finish()}}};
 const start=async()=>{if(starting)return;starting=true;try{
  stopCapture();releasePreview();
  stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:facing},width:{ideal:480},height:{ideal:480}},audio:{echoCancellation:true,noiseSuppression:true}});
  audioTrack=stream.getAudioTracks()[0]||null;
  video.srcObject=stream;video.muted=true;video.controls=false;video.playsInline=true;await video.play().catch(()=>{});
  canvas=document.createElement('canvas');canvas.width=480;canvas.height=480;drawCamera();
  if(!canvas.captureStream)throw Error('Запись видео не поддерживается этим браузером');
  canvasStream=canvas.captureStream(24);recorderStream=new MediaStream([...canvasStream.getVideoTracks(),...(audioTrack?[audioTrack]:[])]);
  $('circleTitle').textContent='Камера готова';timer.textContent='00:00';$('circleCameraWrap').classList.add('is-recording');$('circleSwitch').classList.remove('hidden');$('circleStop').classList.remove('hidden');$('circleRecDot').classList.remove('hidden');$('circleRetake').classList.add('hidden');$('circleSend').classList.add('hidden');$('circleCancel').textContent='Отмена';overlay.classList.remove('hidden');
  chunks=[];const types=['video/webm;codecs=vp8,opus','video/webm;codecs=vp9,opus','video/webm','video/mp4'],mime=types.find(t=>MediaRecorder.isTypeSupported?.(t))||'';
  rec=new MediaRecorder(recorderStream,mime?{mimeType:mime}:undefined);rec.ondataavailable=e=>{if(e.data&&e.data.size)chunks.push(e.data)};
  rec.onerror=()=>{toast('Ошибка записи видеосообщения');stopClock();stopCapture();rec=null;clearTake();hide();resetUI();resetButton()};rec.onstop=finish;rec.start(250);recordStarted=Date.now();$('circleTitle').textContent='Идёт запись';btn.classList.add('recording');btn.textContent='■';btn.title='Остановить запись';
  tick=setInterval(()=>{timer.textContent=clock();if(Date.now()-recordStarted>=30000)stopRecording()},100);
  stream.getVideoTracks().forEach(t=>t.onended=()=>{if(rec?.state==='recording'){toast('Камера отключена');stopRecording()}});
  if(audioTrack)audioTrack.onended=()=>{if(rec?.state==='recording'){toast('Микрофон отключён');stopRecording()}};
 }catch(e){stopClock();stopCapture();resetButton();hide();resetUI();if(e.name==='NotAllowedError'||e.name==='PermissionDeniedError')toast('Разреши ZERO доступ к камере и микрофону');else if(e.name==='NotFoundError')toast('Камера или микрофон не найдены');else toast('Не удалось начать запись: '+(e.message||'ошибка'))}finally{starting=false}};
 const switchCamera=async()=>{
  if(!stream||starting)return;const nextFacing=facing==='environment'?'user':'environment';
  // Stop the previous camera before requesting the next one; the recorder keeps
  // its single canvas video track and audio track, so the recording is not lost.
  const old=stream;stream=null;video.pause();video.srcObject=null;old.getVideoTracks().forEach(t=>{t.onended=null;t.stop()});
  facing=nextFacing;$('circleSwitch').disabled=true;
  try{stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:facing},width:{ideal:480},height:{ideal:480}},audio:false});video.srcObject=stream;video.muted=true;await video.play().catch(()=>{});stream.getVideoTracks().forEach(t=>t.onended=()=>{if(rec?.state==='recording'){toast('Камера отключена');stopRecording()}})}
  catch(e){toast('Не удалось переключить камеру');stopRecording()}
  finally{$('circleSwitch').disabled=false}
 };
 const discard=()=>{stopClock();if(rec?.state==='recording'){rec.onstop=null;try{rec.stop()}catch(e){}}rec=null;stopCapture();clearTake();resetUI();hide();resetButton()};
 const retake=()=>{discard();start()};
 btn.onclick=()=>{if(rec?.state==='recording'){stopRecording();return}if(!selected){toast('Сначала открой чат');return}if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){toast('Запись кружочков доступна в поддерживаемом браузере по HTTPS');return}facing='environment';start()};
 $('circleStop').onclick=stopRecording;$('circleSwitch').onclick=switchCamera;
 $('circleCancel').onclick=discard;$('circleRetake').onclick=retake;
 $('circleSend').onclick=()=>{if(!blob||!selected)return;const receiver=selected.id,file=new File([blob],'circle-'+Date.now()+(blob.type.includes('mp4')?'.mp4':'.webm'),{type:blob.type||'video/webm'}),box=$('messages'),el=h('div','msg mine pending uploading'),wrap=h('div','circle-message'),v=h('video'),play=h('button','circle-play','▶'),localUrl=URL.createObjectURL(blob);
  v.src=localUrl;v.playsInline=true;v.preload='metadata';v.muted=false;play.type='button';play.setAttribute('aria-label','Воспроизвести видеосообщение');play.onclick=async()=>{if(v.paused){try{await v.play()}catch(e){toast('Не удалось воспроизвести видео')}}else v.pause()};v.onplay=()=>play.textContent='Ⅱ';v.onpause=()=>play.textContent='▶';v.onended=()=>play.textContent='▶';
  wrap.append(v,play);el.dataset.localPreviewUrl=localUrl;el.append(wrap,h('div','tm','Подготовка к отправке'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;discard();uploadMedia(file,receiver,cid(),el).then(ok=>{if(ok&&el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}});
 };
 overlay.addEventListener('click',e=>{if(e.target===overlay)discard()});addEventListener('pagehide',()=>{stopClock();stopCapture();if(objectUrl)URL.revokeObjectURL(objectUrl)});
})();

async function uploadMedia(file,receiver,clientId,el){
  el.classList.remove('failed');el.classList.add('pending','uploading');
  const retry=el.querySelector('.retry');if(retry)retry.remove();
  const tm=el.querySelector('.tm');if(tm)tm.textContent='Загрузка '+fileSize(file.size)+'…';
  try{
    const fd=new FormData();fd.append('file',file);fd.append('receiver_id',String(receiver));fd.append('client_id',clientId);
    const d=await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();xhr.open('POST','/api/media/send');xhr.timeout=300000;
      if(token)xhr.setRequestHeader('Authorization','Bearer '+token);
      xhr.upload.onprogress=ev=>{if(ev.lengthComputable&&tm)tm.textContent='Загрузка '+Math.round(ev.loaded/ev.total*100)+'%'};
      xhr.onload=()=>{
        let data={};try{data=JSON.parse(xhr.responseText)}catch{}
        if(xhr.status>=200&&xhr.status<300&&data.message?.id)resolve(data);
        else reject(Error(data.error||(xhr.status===413?'Файл превышает допустимый размер':'Не удалось загрузить файл')));
      };
      xhr.onerror=()=>reject(Error('Соединение прервано во время загрузки'));
      xhr.ontimeout=()=>reject(Error('Загрузка заняла слишком много времени. Попробуй ещё раз'));
      xhr.onabort=()=>reject(Error('Загрузка отменена'));xhr.send(fd);
    });
    el.classList.remove('pending','uploading','failed');el.dataset.messageId=String(d.message.id);
    if(tm)tm.textContent=fmt(d.message.created_at)+' ✓';
    if(selected&&Number(selected.id)===Number(receiver))await loadMessages(true);
    loadChats().catch(()=>{});
    return true;
  }catch(err){
    el.classList.remove('pending','uploading');el.classList.add('failed');
    if(tm)tm.textContent='Ошибка загрузки';
    let rb=el.querySelector('.retry');
    if(!rb){rb=h('button','retry','Повторить');rb.type='button';rb.onclick=()=>uploadMedia(file,receiver,clientId,el).then(ok=>{if(ok&&el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}});el.append(rb)}
    toast(err.message);return false;
  }
}
let voiceRecorder=null,voiceStream=null,voiceChunks=[],voiceTicker=null,voiceStartedAt=0,voiceReceiverId=null,voiceAnalyser=null,voiceAudioContext=null,voiceSource=null,voiceFrame=0;
function voiceClock(){const sec=Math.max(0,Math.floor((Date.now()-voiceStartedAt)/1000));return String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0')}
function buildVoiceWave(){const wave=$('voiceWave');wave.innerHTML='';for(let i=0;i<48;i++){const b=h('i');b.style.height='4px';wave.append(b)}return [...wave.children]}
let voiceBars=[];
let voiceLastWaveAt=0;
function animateVoiceWave(){
  if(!voiceAnalyser||!voiceBars.length)return;
  const now=performance.now();
  if(now-voiceLastWaveAt>55){
    voiceLastWaveAt=now;
    const data=new Uint8Array(voiceAnalyser.fftSize);voiceAnalyser.getByteTimeDomainData(data);
    let sum=0;for(let i=0;i<data.length;i++){const v=(data[i]-128)/128;sum+=v*v}
    const rms=Math.sqrt(sum/data.length),height=Math.max(4,Math.min(32,4+rms*115));
    for(let i=0;i<voiceBars.length-1;i++)voiceBars[i].style.height=voiceBars[i+1].style.height;
    voiceBars[voiceBars.length-1].style.height=height+'px';
  }
  voiceFrame=requestAnimationFrame(animateVoiceWave);
}
function stopVoiceMeter(){
  if(voiceFrame)cancelAnimationFrame(voiceFrame);voiceFrame=0;voiceBars=[];voiceLastWaveAt=0;
  if(voiceAudioContext){try{voiceAudioContext.close()}catch(e){}}
  voiceAudioContext=null;voiceAnalyser=null;voiceSource=null;
  $('voiceMeter')?.classList.remove('active');
  if($('voiceTime'))$('voiceTime').textContent='00:00';
}
function resetVoiceUI(){const b=$('voiceBtn');b.classList.remove('recording');b.title='Записать голосовое сообщение';b.setAttribute('aria-label','Записать голосовое сообщение');b.innerHTML='<svg class="ic"><use href="#i-mic"/></svg>';if(voiceTicker){clearInterval(voiceTicker);voiceTicker=null}stopVoiceMeter()}
async function startVoiceRecording(){
  if(!selected)return;
  voiceReceiverId=selected.id;
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia){toast('Для микрофона открой ZERO по защищённому HTTPS-адресу');return}
  if(!window.MediaRecorder){toast('Запись голоса не поддерживается этим браузером');return}
  try{
    // getUserMedia после нажатия кнопки вызывает системный запрос Android/Chrome.
    voiceStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    voiceChunks=[];
    const types=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'];
    const mime=types.find(t=>MediaRecorder.isTypeSupported?.(t))||'';
    voiceRecorder=new MediaRecorder(voiceStream,mime?{mimeType:mime}:undefined);
    try{
      const AC=window.AudioContext||window.webkitAudioContext;
      if(AC){voiceAudioContext=new AC();voiceAnalyser=voiceAudioContext.createAnalyser();voiceAnalyser.fftSize=128;voiceAnalyser.smoothingTimeConstant=.72;voiceSource=voiceAudioContext.createMediaStreamSource(voiceStream);voiceSource.connect(voiceAnalyser);voiceBars=buildVoiceWave();if(voiceAudioContext.state==='suspended')await voiceAudioContext.resume();animateVoiceWave()}
    }catch(e){voiceAnalyser=null;voiceBars=[];buildVoiceWave()}
    voiceRecorder.ondataavailable=e=>{if(e.data&&e.data.size)voiceChunks.push(e.data)};
    voiceRecorder.onerror=()=>{toast('Не удалось записать голосовое сообщение');voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceReceiverId=null;resetVoiceUI()};
    voiceRecorder.onstop=()=>{
      const actualType=voiceRecorder?.mimeType||mime||'audio/webm';const blob=new Blob(voiceChunks,{type:actualType});
      voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceChunks=[];resetVoiceUI();
      if(blob.size<1200){toast('Запись слишком короткая');return}if(blob.size>MAX_VOICE_BYTES){toast('Голосовое сообщение слишком большое');return}
      const ext=actualType.includes('ogg')?'ogg':actualType.includes('mp4')?'m4a':'webm';const file=new File([blob],'voice-'+Date.now()+'.'+ext,{type:actualType.split(';')[0]});const receiver=voiceReceiverId;voiceReceiverId=null;if(!receiver)return;
      const el=h('div','msg mine pending uploading');const player=h('div','file-card','🎙 Голосовое сообщение · '+voiceClock());el.append(player,h('div','tm','Отправка голосового…'));
      if(selected&&Number(selected.id)===Number(receiver)){const box=$('messages');box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight}else{toast('Отправляю голосовое в чат, где началась запись');}
      uploadMedia(file,receiver,cid(),el)
    };
    voiceStream.getAudioTracks().forEach(t=>{t.onended=()=>{if(voiceRecorder?.state==='recording'){toast('Запись прервана');voiceRecorder.stop()}}});
    voiceStartedAt=Date.now();voiceRecorder.start(250);
    $('voiceMeter').classList.add('active');$('voiceTime').textContent='00:00';
    const b=$('voiceBtn');b.classList.add('recording');b.title='Остановить запись · '+voiceClock();b.setAttribute('aria-label','Остановить запись и отправить');b.innerHTML='<span style="font-size:11px;font-weight:700">●</span>';
    voiceTicker=setInterval(()=>{if(voiceRecorder?.state==='recording'){const time=voiceClock();b.title='Остановить запись · '+time;$('voiceTime').textContent=time}},250)
  }catch(err){
    voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceReceiverId=null;resetVoiceUI();
    if(err.name==='NotAllowedError'||err.name==='PermissionDeniedError')toast('Браузер заблокировал микрофон для ZERO. Сбрось запрет в разрешениях сайта и нажми микрофон снова.');
    else if(err.name==='NotFoundError')toast('Микрофон не найден на устройстве');
    else if(err.name==='NotReadableError')toast('Микрофон занят другим приложением');
    else toast('Не удалось включить микрофон: '+(err.message||'проверь разрешения'));
  }
}
const MAX_VOICE_BYTES=25*1024*1024;
let voiceStarting=false;
$('voiceBtn').onclick=()=>{
  if(voiceRecorder?.state==='recording'){voiceRecorder.stop();return}
  if(!selected){toast('Сначала открой чат');return}
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia){toast('Для микрофона нужен защищённый HTTPS-адрес');return}
  if(voiceStarting)return;voiceStarting=true;
  // getUserMedia вызывается непосредственно после нажатия кнопки.
  startVoiceRecording().finally(()=>{voiceStarting=false});
};
$('fileInput').onchange=e=>{const file=e.target.files&&e.target.files[0];e.target.value='';if(!file||!selected)return;const receiver=selected.id,box=$('messages'),el=h('div','msg mine pending uploading'),clientId=cid();el.dataset.clientId=clientId;if(file.type.startsWith('image/')){const im=h('img','media-preview local-preview');im.src=URL.createObjectURL(file);el.append(im)}else if(file.type.startsWith('video/')){const vv=h('video','media-video local-preview');vv.src=URL.createObjectURL(file);vv.controls=true;el.append(vv)}else if(file.type.startsWith('audio/')){el.append(h('div','file-card','🎙 '+file.name))}else{const card=h('div','file-card');card.append(h('div','av','▤'),h('div','',file.name));el.append(card)}el.append(h('div','tm','Загрузка '+fileSize(file.size)+'…'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;uploadMedia(file,receiver,clientId,el)};

/* profile */
function closeProf(){$('prof').classList.add('hidden')}
$('profBg').onclick=closeProf;$('profX').onclick=closeProf;addEventListener('keydown',e=>{if(e.key==='Escape')closeProf()});
$('peerBtn').onclick=()=>selected&&!selected.isSaved&&openProfile(selected.id);
$('savedOpen').onclick=()=>openUser(savedUser());$('meBtn').onclick=()=>openProfile(me.id);
async function openProfile(id){const sh=$('prof');sh.classList.remove('hidden');$('profForm').classList.add('hidden');$('profBody').innerHTML='<div class="pbody"><div class="av xl sk"></div><h2 class="sk">&nbsp;</h2></div>';
try{if(Number(id)===Number(me.id))await heartbeat();const profile=(await api('/api/profile/'+id)).profile;if(Number(id)===Number(me.id))profile.is_online=true;showProf(profile)}catch(x){closeProf();toast(x.message)}}
// Manage the users blocked by the current account.
$('blockedBtn').onclick=async()=>{
 try{
  const data=await api('/api/blocks');
  const overlay=h('div','sheet'),bg=h('div','sheet-bg'),panel=h('div','panel');overlay.style.zIndex=55;overlay.append(bg,panel);bg.onclick=()=>overlay.remove();
  const head=h('div','th-top');head.append(h('b','','Заблокированные'));const close=h('button','icon-btn','✕');close.type='button';close.onclick=()=>overlay.remove();head.append(close);panel.append(head);
  const list=h('div','th-list');panel.append(list);
  const rows=data.users||[];
  if(!rows.length)list.append(h('div','muted','Ты пока никого не заблокировал.'));
  rows.forEach(u=>{const line=h('div','it');const label=h('span','',u.display_name||u.username);const un=h('button','btn','Разблокировать');un.type='button';un.onclick=async()=>{if(!confirm('Разблокировать '+(u.display_name||u.username)+'?'))return;try{await api('/api/block/'+u.id,{method:'DELETE'});line.remove();toast('Пользователь разблокирован');if(!list.querySelector('.it'))list.append(h('div','muted','Список пуст.'));await Promise.all([loadUsers(),loadChats()])}catch(e){toast(e.message)}};line.append(label,un);list.append(line)});
  document.body.append(overlay);
 }catch(e){toast('Не удалось загрузить список: '+e.message)}
};
function row(l,v){const r=h('div','row');r.append(h('small','',l),h('div','',v));return r}
function showProf(u){curProf=u;const own=u.id===me.id,b=$('profBody');document.documentElement.style.setProperty('--avatar-ring-color',u.avatar_ring_color||'#8064bd');document.documentElement.style.setProperty('--avatar-ring-opacity',String((u.avatar_ring_opacity??1)*100)+'%');document.documentElement.style.setProperty('--avatar-ring-width',(u.avatar_ring_width??5)+'px');b.innerHTML='';$('profForm').classList.add('hidden');
const w=h('div','profile-hero'),cover=h('div','profile-cover');if(u.cover_data&&/^data:image\/(png|jpeg|webp);base64,/.test(u.cover_data)){const ci=h('img');ci.alt='Обложка профиля';ci.src=u.cover_data;cover.append(ci);}w.append(cover);const aw=h('div','profile-avatar-wrap'),av=h('div','av xl');paint(av,u);aw.append(av);w.append(aw,h('h2','',nm(u)),h('div','muted','@'+u.username));
const ps=presenceInfo(u),chip=h('div','presence-chip'),dot=h('span','presence-dot '+(ps.online?'online':'offline'));dot.style.color=ps.color;dot.style.background=ps.color;const label=h('span','',ps.text);label.style.color='var(--tx)';chip.append(dot,label);w.append(chip);
const c=h('div','pcard'),d=new Date(String(u.created_at).replace(' ','T')+'Z');
c.append(row('О себе',u.bio||'Пока ничего не написано'),row('Подпись',u.status||'Не указана'),row('В ZERO с',isNaN(d)?'—':d.toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'})));w.append(c);
if(own){const previews=h('div','pcard');previews.append(row('Когда ты в сети',u.online_text||'В сети'),row('Когда тебя нет',u.offline_text||'Не в сети'));const colorRows=previews.querySelectorAll('.row');if(colorRows[0]){colorRows[0].style.borderLeft='3px solid '+(u.online_color||'#62dfa0');colorRows[0].style.paddingLeft='10px'}if(colorRows[1]){colorRows[1].style.borderLeft='3px solid '+(u.offline_color||'#a69bbd');colorRows[1].style.paddingLeft='10px'}w.append(previews);const info=h('div','hint','Каждый человек выбирает сам, видеть ли пользовательские статусы. Если отключит их, вместо чужих будет видеть свой настроенный вариант.');w.append(info)}
const bt=h('button','btn primary');if(own){bt.innerHTML=ic('edit')+' ';bt.append('Настроить профиль и статусы');bt.onclick=editProf}else{
bt.append(u.blocked_by_me?'Разблокировать':'Заблокировать');bt.classList.toggle('danger',!u.blocked_by_me);
bt.onclick=async()=>{try{if(u.blocked_by_me){await api('/api/block/'+u.id,{method:'DELETE'});u.blocked_by_me=false;toast('Пользователь разблокирован')}else{if(!confirm('Заблокировать '+nm(u)+'?'))return;await api('/api/block/'+u.id,{method:'POST'});u.blocked_by_me=true;toast('Пользователь заблокирован')}await Promise.all([loadUsers(),loadChats()]);showProf(u)}catch(e){toast(e.message)}};
const msgBtn=h('button','btn','Написать сообщение');msgBtn.disabled=!!(u.blocked_by_me||u.blocked_me);msgBtn.style.opacity=msgBtn.disabled?'.45':'1';msgBtn.onclick=()=>{closeProf();if(!selected||selected.id!==u.id)openUser(users.find(x=>x.id===u.id)||u)};w.append(msgBtn)
}if(own)mountEmailCard(w);w.append(bt);b.append(w)}
function editProf(){$('pfName').value=curProf.display_name||'';$('pfStatus').value=curProf.status||'';$('pfBio').value=curProf.bio||'';$('pfOnlineText').value=curProf.online_text||'';$('pfOfflineText').value=curProf.offline_text||'';$('pfOnlineColor').value=curProf.online_color||'#62dfa0';$('pfOfflineColor').value=curProf.offline_color||'#a69bbd';$('pfShareStatus').checked=!!curProf.show_custom_statuses;myProf=curProf;syncAnimationEditor();$('pfReceiptColor').value=curProf.receipt_read_color||'#c6a8ff';applyReceiptReadColor(curProf.receipt_read_color||'#c6a8ff');$('pfAnimationOptions').classList.add('hidden');$('pfAnimationsExpand').setAttribute('aria-expanded','false');$('pfRingColor').value=curProf.avatar_ring_color||'#8064bd';$('pfRingOpacity').value=curProf.avatar_ring_opacity??1;$('pfRingWidth').value=curProf.avatar_ring_width??5;$('pfAvatarFile').value='';$('pfCoverFile').value='';$('profBody').innerHTML='';$('profForm').classList.remove('hidden')}

function readProfileImage(input,key){
 input.onchange=()=>{
  const f=input.files&&input.files[0];if(!f)return;
  if(!['image/png','image/jpeg','image/webp'].includes(f.type)){toast('Выбери PNG, JPG или WebP');input.value='';return}
  if(f.size>8*1024*1024){toast('Изображение должно быть не больше 8 МБ');input.value='';return}
  const r=new FileReader();
  r.onload=()=>{
   const im=new Image();
   im.onload=()=>{
    const avatar=key==='avatar_data',maxW=avatar?256:1600,maxH=avatar?256:1000;
    let scale=Math.min(1,maxW/im.width,maxH/im.height);
    let w=Math.max(1,Math.round(im.width*scale)),hh=Math.max(1,Math.round(im.height*scale));
    const c=document.createElement('canvas'),x=c.getContext('2d',{alpha:false});
    x.imageSmoothingEnabled=true;x.imageSmoothingQuality='high';
    if(avatar){
      c.width=256;c.height=256;
      const coverScale=Math.max(256/im.width,256/im.height),dw=im.width*coverScale,dh=im.height*coverScale;
      x.drawImage(im,(256-dw)/2,(256-dh)/2,dw,dh);
    }else{
      c.width=w;c.height=hh;x.drawImage(im,0,0,w,hh);
    }
    const limit=avatar?190000:780000;
    let quality=avatar?0.78:0.84,data=c.toDataURL('image/jpeg',quality);
    while(data.length>limit&&quality>0.5){quality-=0.06;data=c.toDataURL('image/jpeg',quality)}
    while(data.length>limit&&!avatar&&w>700){
      w=Math.round(w*.82);hh=Math.round(hh*.82);c.width=w;c.height=hh;
      x.drawImage(im,0,0,w,hh);data=c.toDataURL('image/jpeg',0.66);
    }
    if(data.length>limit){toast('Не удалось достаточно сжать изображение. Выбери фото поменьше.');return}
    curProf[key]=data;
    toast(avatar?'Фото выбрано — нажми «Сохранить»':'Обложка обработана без искажения пропорций — нажми «Сохранить»');
   };
   im.onerror=()=>toast('Не удалось открыть изображение');
   im.src=String(r.result||'');
  };
  r.onerror=()=>toast('Не удалось прочитать изображение');
  r.readAsDataURL(f);
 };
}
readProfileImage($('pfAvatarFile'),'avatar_data');readProfileImage($('pfCoverFile'),'cover_data');
$('pfReset').onclick=()=>{$('pfOnlineText').value='';$('pfOfflineText').value='';$('pfOnlineColor').value='#62dfa0';$('pfOfflineColor').value='#a69bbd';$('pfShareStatus').checked=true;toast('Статусы возвращены к стандартным')};
$('pfCancel').onclick=()=>showProf(curProf);
$('profForm').onsubmit=async e=>{e.preventDefault();const b=$('pfSave');b.classList.add('loading');
try{const d=await api('/api/me',{method:'PUT',body:JSON.stringify({display_name:$('pfName').value,status:$('pfStatus').value,bio:$('pfBio').value,online_text:$('pfOnlineText').value,offline_text:$('pfOfflineText').value,online_color:$('pfOnlineColor').value,offline_color:$('pfOfflineColor').value,show_custom_statuses:$('pfShareStatus').checked,animations_enabled:!$('pfAnimations').checked,animations_config:Object.fromEntries([...document.querySelectorAll('[data-animation]')].map(x=>[x.dataset.animation,x.checked])),avatar_data:curProf.avatar_data||'',cover_data:curProf.cover_data||'',avatar_ring_color:$('pfRingColor').value,avatar_ring_opacity:Number($('pfRingOpacity').value),avatar_ring_width:Number($('pfRingWidth').value),receipt_read_color:$('pfReceiptColor').value})});myProf=d.profile;applyAnimationPreference(d.profile.animations_enabled,d.profile.animations_config);applyReceiptReadColor(d.profile.receipt_read_color);paintMe();showProf(d.profile);toast('Профиль сохранён')}catch(x){toast(x.message)}finally{b.classList.remove('loading')}};
function logoutLocal(){removeParticleLayer();token='';me=null;myProf=null;selected=null;users=[];usersSig='';chats=[];chatsSig='';localStorage.removeItem('nx_token');localStorage.removeItem('nx_user');if(timer)clearInterval(timer);closeProf();$('q').value='';$('dialog').classList.add('hidden');$('empty').classList.remove('hidden');$('shell').classList.remove('chat-open');$('shell').classList.add('hidden');const a=$('auth');a.classList.remove('hidden','view-in');void a.offsetWidth;a.classList.add('view-in')}

// Уведомления можно включать и выключать в любой момент.
(()=>{
  const top=document.querySelector('.side-top');if(!top)return;
  const b=h('button','icon-btn');
  b.type='button';b.id='notificationsToggle';
  const draw=()=>{
    const on=notificationsEnabled();
    b.innerHTML=ic(on?'bell':'bell-off');
    b.title=on?'Отключить уведомления':'Включить уведомления';
    b.setAttribute('aria-label',b.title);
    b.setAttribute('aria-pressed',String(on));
    b.classList.toggle('is-on',on);
  };
  b.onclick=async()=>{
    if(notificationsEnabled()){
      localStorage.setItem('zero_notifications','0');
      draw();toast('Уведомления отключены');return;
    }
    if(!('Notification'in window)){toast('Уведомления не поддерживаются браузером');return}
    if(Notification.permission==='denied'){toast('Разреши уведомления ZERO в настройках сайта браузера');return}
    let permission=Notification.permission;
    if(permission!=='granted')permission=await Notification.requestPermission();
    if(permission==='granted'){
      localStorage.setItem('zero_notifications','1');draw();
      toast('Уведомления включены');pollNotifications();
    }else toast('Разрешение на уведомления не выдано');
  };
  draw();top.append(b);
})();

async function performLogout(){
  try{await api('/api/logout',{method:'POST'})}catch(e){}
  logoutLocal();
}
$('logout').onclick=()=>{
  showActionConfirm(
    'Выйти из аккаунта?',
    'Ты действительно хочешь выйти из своего аккаунта ZERO? Для продолжения потребуется снова войти',
    'Выйти',
    performLogout,
    true
  );
};
/* ===== почта и восстановление пароля ===== */
function resetTokenFromHash(){const m=/^#reset=([A-Za-z0-9_-]{20,100})$/.exec(location.hash);return m?m[1]:''}
let resetToken='';
function authView(v){
  $('tabs').classList.toggle('hidden',v!=='main');
  $('authForm').classList.toggle('hidden',v!=='main');
  $('forgotForm').classList.toggle('hidden',v!=='forgot');
  $('regCodeForm').classList.toggle('hidden',v!=='regcode');
  $('resetForm').classList.toggle('hidden',v!=='reset');
  if(v==='main'){mode(false);return}
  const T={forgot:['Восстановление доступа','Укажи почту, привязанную к аккаунту'],reset:['Новый пароль','Придумай новый пароль для входа'],regcode:['Подтверди почту','Введи код из письма']}[v];
  $('authTitle').textContent=T[0];$('authSub').textContent=T[1];
  const f=$('authHead');f.classList.remove('swap');void f.offsetWidth;f.classList.add('swap');
}
let signupEmail='',rcTimer=null;
function rcCooldown(sec){clearInterval(rcTimer);const b=$('rcAgain');b.disabled=true;const t=()=>{if(sec<=0){clearInterval(rcTimer);b.disabled=false;b.textContent='Отправить код ещё раз';return}b.textContent='Отправить ещё раз через '+sec+' с';sec--};t();rcTimer=setInterval(t,1000)}
async function startSignup(){
  const d=await api('/api/register/start',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value,email:$('regEmail').value.trim()})});
  signupEmail=d.email;$('rcHint').textContent='Код отправлен на '+d.email+'. Он действует 10 минут. Загляни и в «Спам».';$('rcCode').value='';$('rcMsg').textContent='';authView('regcode');rcCooldown(d.resend_in||60);$('rcCode').focus();
}
$('rcBack').onclick=()=>{clearInterval(rcTimer);authView('main');mode(true)};
$('rcAgain').onclick=async()=>{if(busy)return;busy=true;const m=$('rcMsg');m.className='err';m.textContent='';
  try{const d=await api('/api/register/start',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value,email:signupEmail})});rcCooldown(d.resend_in||60)}catch(x){m.textContent=x.message}finally{busy=false}};
$('regCodeForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('rcBtn'),m=$('rcMsg');b.classList.add('loading');m.className='err';m.textContent='';
  try{const d=await api('/api/register/confirm',{method:'POST',body:JSON.stringify({email:signupEmail,code:$('rcCode').value.trim()})});clearInterval(rcTimer);token=d.token;me=d.user;localStorage.setItem('nx_token',token);localStorage.setItem('nx_user',JSON.stringify(me));$('password').value='';await enter()}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
function leaveReset(){resetToken='';if(location.hash)history.replaceState(null,'',location.pathname+location.search);authView('main')}
$('forgotLink').onclick=()=>{$('fpMsg').textContent='';$('fpMsg').className='err';authView('forgot')};
$('fpBack').onclick=leaveReset;$('rpBack').onclick=leaveReset;
$('forgotForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('fpBtn'),m=$('fpMsg');b.classList.add('loading');m.className='err';m.textContent='';
  try{const d=await api('/api/password/forgot',{method:'POST',body:JSON.stringify({email:$('fpEmail').value.trim()})});m.className='err ok';m.textContent=d.message}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
async function initReset(){
  resetToken=resetTokenFromHash();if(!resetToken)return;
  if(me||token)logoutLocal();
  $('rpMsg').textContent='';$('rpMsg').className='err';$('rpPass').value='';$('rpPass2').value='';
  try{await api('/api/password/reset/check',{method:'POST',body:JSON.stringify({token:resetToken})});authView('reset')}
  catch(x){history.replaceState(null,'',location.pathname+location.search);resetToken='';authView('forgot');const m=$('fpMsg');m.className='err';m.textContent=x.message+'. Запроси новую ссылку'}
}
$('resetForm').onsubmit=async e=>{e.preventDefault();if(busy)return;const m=$('rpMsg');m.className='err';m.textContent='';
  const p1=$('rpPass').value,p2=$('rpPass2').value;
  if(p1.length<6){m.textContent='Пароль должен быть не короче 6 символов';return}
  if(p1!==p2){m.textContent='Пароли не совпадают';return}
  busy=true;const b=$('rpBtn');b.classList.add('loading');
  try{await api('/api/password/reset',{method:'POST',body:JSON.stringify({token:resetToken,password:p1})});$('rpPass').value='';$('rpPass2').value='';leaveReset();$('authSub').textContent='Пароль изменён — войди с новым паролем';toast('Пароль изменён. Войди с новым паролем')}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
addEventListener('hashchange',()=>{if(resetTokenFromHash())initReset()});

function mountEmailCard(w){
  const c=h('div','pcard'),r=row('Электронная почта','Загрузка…'),val=r.lastChild;c.append(r);
  const act=h('button','link-btn','');act.type='button';act.style.paddingBottom='14px';act.classList.add('hidden');c.append(act);w.append(c);
  api('/api/email').then(st=>{
    val.textContent=st.email?st.email+' · Подтверждена':'Не привязана';
    if(st.pending_email)val.append(h('div','hint','Ожидает подтверждения: '+st.pending_email));
    act.textContent=st.email?'Изменить почту':'Привязать почту';act.classList.remove('hidden');act.onclick=()=>openEmailPanel(st);
  }).catch(()=>{val.textContent='Не удалось загрузить'});
}
function openEmailPanel(st){
  const b=$('profBody');b.innerHTML='';$('profForm').classList.add('hidden');
  const w=h('div','pbody mail-panel'),msg=h('div','err','');
  w.append(h('h2','','Электронная почта'));
  w.append(h('p','muted',st.email?('Сейчас привязана: '+st.email+'. Новый адрес заменит её только после подтверждения кодом.'):'Почта нужна, чтобы восстановить доступ к аккаунту, если забудешь пароль.'));
  if(st.configured===false)w.append(h('div','hint','Отправка писем на сервере пока не настроена — код отправить не получится.'));
  const f1=h('form',''),l1=h('label','','Адрес почты'),i1=h('input','');i1.id='mailInput';l1.htmlFor='mailInput';i1.type='email';i1.maxLength=254;i1.placeholder='name@example.com';i1.autocomplete='email';i1.autocapitalize='none';i1.required=true;
  const s1=h('button','btn primary');s1.style.marginTop='18px';s1.append(h('span','','Отправить код'));f1.append(l1,i1,s1);
  const f2=h('form','hidden'),l2=h('label','','Код из письма'),i2=h('input','');i2.id='mailCode';l2.htmlFor='mailCode';i2.inputMode='numeric';i2.maxLength=6;i2.autocomplete='one-time-code';i2.placeholder='123456';i2.required=true;
  const hint2=h('div','hint',''),s2=h('button','btn primary');s2.style.marginTop='18px';s2.append(h('span','','Подтвердить'));
  const again=h('button','link-btn','Отправить код ещё раз'),other=h('button','link-btn','Указать другой адрес');again.type='button';other.type='button';
  f2.append(l2,i2,hint2,s2,again,other);
  const back=h('button','link-btn','← Назад к профилю');back.type='button';back.onclick=()=>{clearInterval(cd);showProf(curProf)};
  w.append(f1,f2,msg,back);b.append(w);
  let sentTo='',cd=null,sending=false;
  const startCooldown=sec=>{clearInterval(cd);again.disabled=true;const tickCd=()=>{if(sec<=0){clearInterval(cd);again.disabled=false;again.textContent='Отправить код ещё раз';return}again.textContent='Отправить ещё раз через '+sec+' с';sec--};tickCd();cd=setInterval(tickCd,1000)};
  const send=async(email,btn)=>{if(sending)return;sending=true;msg.className='err';msg.textContent='';btn.classList.add('loading');
    try{const d=await api('/api/email/request',{method:'POST',body:JSON.stringify({email})});sentTo=d.email;hint2.textContent='Код отправлен на '+d.email+'. Он действует 10 минут. Загляни и в «Спам».';f1.classList.add('hidden');f2.classList.remove('hidden');i2.value='';i2.focus();startCooldown(d.resend_in||60)}
    catch(x){msg.textContent=x.message}finally{sending=false;btn.classList.remove('loading')}};
  f1.onsubmit=e=>{e.preventDefault();send(i1.value.trim(),s1)};
  again.onclick=()=>send(sentTo,again);
  other.onclick=()=>{clearInterval(cd);f2.classList.add('hidden');f1.classList.remove('hidden');msg.textContent='';i1.focus()};
  f2.onsubmit=async e=>{e.preventDefault();if(sending)return;sending=true;msg.className='err';msg.textContent='';s2.classList.add('loading');
    try{await api('/api/email/confirm',{method:'POST',body:JSON.stringify({code:i2.value.trim()})});clearInterval(cd);toast('Почта подтверждена');showProf(curProf)}
    catch(x){msg.textContent=x.message}finally{sending=false;s2.classList.remove('loading')}};
  if(st.pending_email){sentTo=st.pending_email;hint2.textContent='Код отправлен на '+sentTo+'. Введи его ниже.';f1.classList.add('hidden');f2.classList.remove('hidden');again.disabled=false}
}
if(resetTokenFromHash())initReset();else if(token&&me)enter();

/* ZERO Theme Studio v0.8 — темы хранятся в браузере, сервер и БД не затрагиваются */
(()=>{
const DEF={a1:'#8064bd',a2:'#625a91',tx:'#eeedf4',mtx:'#f0eef6',other:'#282733',bubOp:1,bgMode:'default',bg1:'#101016',bg2:'#1a1922',angle:135,img:'',dim:.35,barOn:false,bar:'#171620',sideMode:'default',side1:'#171620',side2:'#201e2b',voiceIn:'#302e3a',voiceOut:'#554875',surface:'#171620',panel:'#201e2a',input:'#111017',menu:'#211f2b',line:'#34313f',icon:'#aaa5b7',statusOn:'#69c99c',statusOff:'#9691a3',reply:'#a996d8',radius:19,msgWidth:82,fontScale:1,surfaceOpacity:1,sideImg:'',sideAttach:true,bgBlur:0};
const COL=/^#[0-9a-f]{6}$/i,IMG=/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+\/=]+$/;
const num=(v,a,b,d)=>{const n=Number(v);return isFinite(n)?Math.min(b,Math.max(a,n)):d};
// Проверка и очистка темы: только известные поля и безопасные значения
function clean(raw){
  if(!raw||typeof raw!=='object'||Array.isArray(raw))return null;
  const t={...DEF};
  ['a1','a2','tx','mtx','other','bg1','bg2','bar','side1','side2','voiceIn','voiceOut','surface','panel','input','menu','line','icon','statusOn','statusOff','reply'].forEach(k=>{if(typeof raw[k]==='string'&&COL.test(raw[k]))t[k]=raw[k].toLowerCase()});
  t.bubOp=num(raw.bubOp,.3,1,1);t.angle=Math.round(num(raw.angle,0,360,135));t.dim=num(raw.dim,0,.8,.35);t.radius=num(raw.radius,10,30,19);t.msgWidth=num(raw.msgWidth,65,96,82);t.fontScale=num(raw.fontScale,.85,1.2,1);t.surfaceOpacity=num(raw.surfaceOpacity,.65,1,1);t.bgBlur=num(raw.bgBlur,0,24,0);
  if(['default','solid','gradient','image'].includes(raw.bgMode))t.bgMode=raw.bgMode;
  t.barOn=raw.barOn===true;if(['default','solid','gradient'].includes(raw.sideMode))t.sideMode=raw.sideMode;
  if(typeof raw.img==='string'&&raw.img.length<=700000&&IMG.test(raw.img))t.img=raw.img;
  if(t.bgMode==='image'&&!t.img)t.bgMode='default';
  t.sideImg=typeof raw.sideImg==='string'&&raw.sideImg.length<=700000&&IMG.test(raw.sideImg)?raw.sideImg:'';
  t.sideAttach=raw.sideAttach!==false;
  return t;
}
const KEY=()=>'zero_themes_v1_'+((me&&me.id)||'guest');
function load(){
  try{
    const s=JSON.parse(localStorage.getItem(KEY())||'{}'),o={g:clean(s.g),c:{},s:[]};
    if(s.c&&typeof s.c==='object')for(const k in s.c){const t=clean(s.c[k]);if(t)o.c[k]=t}
    if(Array.isArray(s.s))s.s.slice(0,30).forEach(x=>{const t=clean(x&&x.t);if(t)o.s.push({id:String(x.id||Date.now()).slice(0,40),n:String(x.n||'Тема').slice(0,40),t})});
    return o;
  }catch(e){return{g:null,c:{},s:[]}}
}
function save(o){try{localStorage.setItem(KEY(),JSON.stringify(o));pushAccountThemes(o);return true}catch(e){toast('Не хватило места для темы (слишком большая картинка?)');return false}}
const rgba=(hx,a)=>{const n=parseInt(hx.slice(1),16);return 'rgba('+(n>>16&255)+','+(n>>8&255)+','+(n&255)+','+a+')'};
const mixHex=(a,b,t)=>{
  const A=[1,3,5].map(i=>parseInt(a.slice(i,i+2),16));
  const B=[1,3,5].map(i=>parseInt(b.slice(i,i+2),16));
  return '#'+A.map((v,i)=>Math.round(v*(1-t)+B[i]*t).toString(16).padStart(2,'0')).join('');
};
const luminance=hx=>{
  const c=[1,3,5].map(i=>parseInt(hx.slice(i,i+2),16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
  return .2126*c[0]+.7152*c[1]+.0722*c[2];
};
const accessibleIcon=(accent,surface)=>{
  const light=luminance(surface)>.42;
  return mixHex(accent,light?'#17151f':'#ffffff',light?.58:.48);
};
const VARS=['--v','--grad','--tx','--th-mine','--th-other','--th-mtx','--th-chatbg','--th-bar','--th-side','--z-surface','--z-panel','--z-input','--z-menu','--z-line','--z-icon','--z-voice-in','--z-voice-out','--z-status-on','--z-status-off','--z-reply','--z-radius','--z-msg-width','--z-font-scale','--z-surface-opacity','--z-app-bg','--z-icon-active'];
function paint(el,t){
  VARS.forEach(v=>el.style.removeProperty(v));
  if(!t)return;
  const S=(k,v)=>el.style.setProperty(k,v);
  S('--v',t.a1);S('--grad','linear-gradient(135deg,'+t.a1+','+t.a2+')');S('--tx',t.tx);
  S('--th-mine','linear-gradient(135deg,'+rgba(t.a1,t.bubOp)+','+rgba(t.a2,t.bubOp)+')');
  S('--th-other',rgba(t.other,t.bubOp));S('--th-mtx',t.mtx);
  S('--th-bar',t.barOn?t.bar:t.surface);
  S('--th-side',t.sideMode==='solid'?t.side1:t.sideMode==='gradient'?'linear-gradient(180deg,'+t.side1+','+t.side2+')':t.surface);
  S('--z-surface',rgba(t.surface,t.surfaceOpacity));S('--z-panel',rgba(t.panel,t.surfaceOpacity));
  S('--z-input',t.input);S('--z-menu',t.menu);S('--z-line',t.line);
  /* Цвет пиктограмм автоматически адаптируется к акценту и яркости панели. */
  S('--z-icon',accessibleIcon(t.a1,t.surface));S('--z-icon-active',accessibleIcon(t.a1,t.menu));
  S('--z-voice-in',t.voiceIn);S('--z-voice-out',t.voiceOut);S('--z-status-on',t.statusOn);
  S('--z-status-off',t.statusOff);S('--z-reply',t.reply);S('--z-radius',t.radius+'px');
  S('--z-msg-width',t.msgWidth+'%');S('--z-font-scale',t.fontScale);S('--z-surface-opacity',t.surfaceOpacity);
  let bg='transparent';
  if(t.bgMode==='solid')bg=t.bg1;
  else if(t.bgMode==='gradient')bg='linear-gradient('+t.angle+'deg,'+t.bg1+','+t.bg2+')';
  else if(t.bgMode==='image'&&t.img)bg='linear-gradient(rgba(0,0,0,'+t.dim+'),rgba(0,0,0,'+t.dim+')),url("'+t.img+'") center/cover';
  S('--th-chatbg',bg);S('--z-chat-blur',t.bgBlur+'px');S('--z-app-bg',t.bgMode==='default'?'linear-gradient(145deg,#101016,#171520)':bg);
  ['leftRail','rightRail'].forEach(id=>{const rail=$(id);if(!rail)return;rail.classList.toggle('detached',!t.sideAttach);rail.querySelector('.rail-art').style.backgroundImage=t.sideImg?'url("'+t.sideImg+'")':'none';rail.querySelector('.rail-art').style.backgroundColor=t.sideAttach?'transparent':'var(--z-panel)'});

}
function setLayout(m,t){if(!m)return;if(t)m.dataset.th='1';else delete m.dataset.th}
function applyAll(){
  const st=load(),ct=(selected&&st.c[selected.id])||null;
  paint(document.documentElement,st.g||DEF);paint($('dialog'),ct);
  setLayout($('messages'),ct||st.g);
}
let themeCloudTimer=null,themeCloudBusy=false;
async function pullAccountThemes(){
  if(!token||!me)return;
  try{
    const remote=await api('/api/theme');
    if(remote&&remote.theme){
      localStorage.setItem(KEY(),JSON.stringify(remote.theme));
      applyAll();
    }else{
      const local=load();
      if(local.g||Object.keys(local.c).length||local.s.length)
        await api('/api/theme',{method:'PUT',body:JSON.stringify(local)});
    }
  }catch(e){/* local storage remains the offline fallback */}
}
function pushAccountThemes(snapshot){
  if(!token||!me)return;
  if(themeCloudTimer)clearTimeout(themeCloudTimer);
  themeCloudTimer=setTimeout(async()=>{
    if(themeCloudBusy){themeCloudTimer=setTimeout(()=>pushAccountThemes(snapshot),500);return;}
    if(!token||!me)return;
    themeCloudBusy=true;
    try{await api('/api/theme',{method:'PUT',body:JSON.stringify(snapshot)})}
    catch(e){/* Keep local copy; retry on the next save or next login. */}
    finally{themeCloudBusy=false}
  },450);
}
const _ou=openUser,_cc=closeChat,_en=enter;
openUser=function(){const r=_ou.apply(this,arguments);applyAll();return r};
closeChat=function(){const r=_cc.apply(this,arguments);applyAll();return r};
enter=async function(){applyAll();const r=await _en.apply(this,arguments);await pullAccountThemes();checkHash();return r};


/* ---------- импорт / экспорт ---------- */
function parseImport(text){
  text=String(text||'').trim();
  if(!text||text.length>1000000)throw Error('bad');
  let raw;
  if(text[0]==='{'){const o=JSON.parse(text);raw=o&&o.zero_theme===1?o.theme:null}
  else{
    const i=text.indexOf('#theme=');let b=i>=0?text.slice(i+7):text;
    if(b.length>20000)throw Error('bad');
    b=b.replace(/-/g,'+').replace(/_/g,'/');while(b.length%4)b+='=';
    raw=JSON.parse(decodeURIComponent(escape(atob(b))));
  }
  const t=clean(raw);if(!t)throw Error('bad');return t;
}
function linkFor(t){
  const c={...t},hadImg=c.bgMode==='image';c.img='';if(hadImg)c.bgMode='default';
  const b=btoa(unescape(encodeURIComponent(JSON.stringify(c)))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
  return{url:location.origin+location.pathname+'#theme='+b,hadImg};
}
function exportFile(n,t){
  const blob=new Blob([JSON.stringify({zero_theme:1,name:n,theme:t})],{type:'application/json'}),a=h('a');
  a.href=URL.createObjectURL(blob);a.download=(n.replace(/[^\w\-а-яё ]+/gi,'').trim()||'theme')+'.zerotheme';
  document.body.append(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500);
}
function checkHash(){
  if(token&&location.hash.indexOf('#theme=')===0){
    try{const t=parseImport(location.hash);history.replaceState(history.state,'',location.pathname+location.search);setTimeout(()=>openStudio('g',t),600);toast('Получена тема — посмотри предпросмотр')}catch(e){}
  }
}
async function shrink(file){
  const url=URL.createObjectURL(file);
  try{
    const im=await new Promise((ok,no)=>{const i=new Image();i.onload=()=>ok(i);i.onerror=no;i.src=url});
    let side=1280,q=.78;
    for(let n=0;n<8;n++){
      const k=Math.min(1,side/Math.max(im.width,im.height)),c=document.createElement('canvas');
      c.width=Math.max(1,Math.round(im.width*k));c.height=Math.max(1,Math.round(im.height*k));
      c.getContext('2d').drawImage(im,0,0,c.width,c.height);
      const d=c.toDataURL('image/jpeg',q);if(d.length<=450000)return d;
      side*=.8;q=Math.max(.5,q-.06);
    }
    throw Error('big');
  }finally{URL.revokeObjectURL(url)}
}

/* ---------- интерфейс студии ---------- */
let ov=null,draft=null,scope='g';
const B=(t,c,f)=>{const b=h('button','btn '+(c||''),t);b.type='button';b.onclick=f;return b};
const SPEC=[
 {k:'a1',l:'Акцент 1 (кнопки, мои сообщения)',t:'color'},{k:'a2',l:'Акцент 2',t:'color'},
 {k:'tx',l:'Цвет текста интерфейса',t:'color'},{k:'mtx',l:'Цвет текста сообщений',t:'color'},{k:'other',l:'Чужие сообщения',t:'color'},
 {k:'bubOp',l:'Прозрачность сообщений',t:'range',min:.3,max:1,st:.05},
 {k:'bgMode',l:'Фон чата',t:'select',o:[['default','По умолчанию'],['solid','Однотонный'],['gradient','Градиент'],['image','Картинка']]},
 {k:'bg1',l:'Цвет фона',t:'color',s:d=>['solid','gradient'].includes(d.bgMode)},
 {k:'bg2',l:'Второй цвет',t:'color',s:d=>d.bgMode==='gradient'},
 {k:'angle',l:'Угол градиента',t:'range',min:0,max:360,st:5,s:d=>d.bgMode==='gradient'},
 {k:'img',l:'Картинка',t:'file',s:d=>d.bgMode==='image'},
 {k:'dim',l:'Затемнение картинки',t:'range',min:0,max:.8,st:.05,s:d=>d.bgMode==='image'},
 {k:'bgBlur',l:'Размытие фона чата',t:'range',min:0,max:24,st:1,s:d=>d.bgMode==='image'},
 {k:'barOn',l:'Красить шапку и поле ввода',t:'check'},
 {k:'bar',l:'Цвет шапки и поля ввода',t:'color',s:d=>d.barOn},
 {k:'sideMode',l:'Главное меню (все чаты)',t:'select',g:1,o:[['default','По умолчанию'],['solid','Однотонное'],['gradient','Градиент']]},
 {k:'side1',l:'Цвет меню',t:'color',g:1,s:d=>d.sideMode!=='default'},
 {k:'side2',l:'Второй цвет меню',t:'color',g:1,s:d=>d.sideMode==='gradient'},
 {k:'sideImg',l:'Картинка боковых областей',t:'file',g:1},
 {k:'sideAttach',l:'Слить боковые области с фоном',t:'check',g:1},
  {k:'voiceIn',l:'Входящие голосовые',t:'color'},{k:'voiceOut',l:'Исходящие голосовые',t:'color'},
  {k:'surface',l:'Поверхность панелей',t:'color'},{k:'panel',l:'Карточки и окна',t:'color'},
  {k:'input',l:'Поля ввода',t:'color'},{k:'menu',l:'Контекстные меню',t:'color'},
  {k:'line',l:'Разделители',t:'color'},
  {k:'statusOn',l:'Статус онлайн',t:'color'},{k:'statusOff',l:'Статус офлайн',t:'color'},
  {k:'reply',l:'Ответы на сообщения',t:'color'},
  {k:'surfaceOpacity',l:'Прозрачность панелей',t:'range',min:.65,max:1,st:.05},
  {k:'radius',l:'Скругление элементов',t:'range',min:10,max:30,st:1},
  {k:'msgWidth',l:'Ширина сообщений (%)',t:'range',min:65,max:96,st:1},
  {k:'fontScale',l:'Размер текста',t:'range',min:.85,max:1.2,st:.05},
];
function closeStudio(){if(ov){ov.remove();ov=null}}
addEventListener('keydown',e=>{if(e.key==='Escape')closeStudio()});
function openStudio(sc,start){
  closeStudio();scope=(sc==='c'&&selected)?'c':'g';
  const st=load();
  draft=clean(start)||clean(scope==='g'?st.g:st.c[selected.id])||{...DEF};
  ov=h('div','sheet');ov.id='thStudio';ov.style.zIndex=25;
  const bgd=h('div','sheet-bg');bgd.onclick=closeStudio;
  const p=h('div','panel th-panel');ov.append(bgd,p);
  const top=h('div','th-top');top.append(h('b','','Тема ZERO'));
  const x=h('button','icon-btn','✕');x.type='button';x.onclick=closeStudio;top.append(x);p.append(top);
  const tabs=h('div','th-tabs'),t1=h('button','th-tab','Для всех чатов'),t2=h('button','th-tab','Только этот чат');
  t1.type=t2.type='button';t1.onclick=()=>openStudio('g',draft);t2.onclick=()=>openStudio('c',draft);
  tabs.append(t1);if(selected)tabs.append(t2);p.append(tabs);
  const pw=h('div','th-pw'),fs=h('div','th-fs'),pc=h('div','th-pc'),prev=h('div','messages th-prev');
  pc.append(h('div','th-fh','Профиль'),prev,h('div','th-fi','Написать сообщение…'));pw.append(fs,pc);
  prev.append(h('div','msg','Привет! Так выглядят чужие сообщения'),h('div','msg mine','Привет!'),h('div','msg','Фон, цвета и ширина видны сразу'));
  const demoVoice=(mine)=>{
    const bubble=h('div','msg'+(mine?' mine':''));
    const player=h('div','voice-player'),play=h('button','voice-play','▶');
    play.type='button';play.setAttribute('aria-label','Предпросмотр голосового сообщения');
    const main=h('div','voice-player-main'),wave=h('div','voice-player-wave'),meta=h('div','voice-player-meta');
    for(let i=0;i<30;i++){const bar=h('i');bar.style.height=(5+Math.round((Math.abs(Math.sin(i*.72))*.65+Math.abs(Math.cos(i*.29))*.35)*21))+'px';if(i<9)bar.classList.add('played');wave.append(bar)}
    meta.append(h('span','',mine?'0:08':'0:04'),h('span','','0:12'));
    main.append(wave,meta);player.append(play,main);bubble.append(player);return bubble;
  };
  prev.append(demoVoice(false),demoVoice(true));
  [...prev.children].forEach((e,i)=>e.dataset.cls=['m','s','l','voice-in','voice-out'][i]);
  p.append(pw);
  const rows=[];
  function sync(){
    paint(pw,draft);setLayout(prev,draft);fs.style.display=scope==='g'?'':'none';
    rows.forEach(({r,inp,f})=>{if(f.t==='check')inp.checked=!!draft[f.k];else if(f.t==='color'){inp._picker.value=draft[f.k];inp._hex.value=draft[f.k]}else if(f.t!=='file')inp.value=draft[f.k];r.style.display=((f.g&&scope!=='g')||(f.s&&!f.s(draft)))?'none':''});
    t1.classList.toggle('on',scope==='g');t2.classList.toggle('on',scope==='c');
  }
  SPEC.forEach(f=>{
    const r=h('div','th-row'),lb=h('label','',f.l);let inp;
    if(f.t==='color'){
      inp=h('div','th-color-pair');const picker=h('input'),hex=h('input');
      picker.type='color';hex.type='text';hex.maxLength=7;hex.placeholder='#RRGGBB';hex.autocomplete='off';
      picker.oninput=()=>{draft[f.k]=picker.value;hex.value=picker.value;sync()};
      hex.onchange=()=>{const v=hex.value.trim();if(/^#[0-9a-f]{6}$/i.test(v)){draft[f.k]=v.toLowerCase();picker.value=v;sync()}else{hex.value=draft[f.k];toast('Введи цвет в формате #RRGGBB')}};
      inp.append(picker,hex);inp._picker=picker;inp._hex=hex;
    }
    else if(f.t==='range'){inp=h('input');inp.type='range';inp.min=f.min;inp.max=f.max;inp.step=f.st;inp.oninput=()=>{draft[f.k]=Number(inp.value);sync()}}
    else if(f.t==='select'){inp=h('select');f.o.forEach(o=>{const op=h('option','',o[1]);op.value=o[0];inp.append(op)});inp.onchange=()=>{draft[f.k]=inp.value;sync()}}
    else if(f.t==='check'){inp=h('input');inp.type='checkbox';inp.onchange=()=>{draft[f.k]=inp.checked;sync()}}
    else{
      inp=h('div','th-file');const fi=h('input');fi.type='file';fi.accept='image/png,image/jpeg,image/webp';fi.hidden=true;
      fi.onchange=async()=>{
        const file=fi.files&&fi.files[0];fi.value='';if(!file)return;
        if(!/^image\/(png|jpeg|webp)$/.test(file.type)){toast('Нужен PNG, JPEG или WebP');return}
        try{draft[f.k]=await shrink(file);if(f.k==='img')draft.bgMode='image';sync()}catch(e){toast('Не удалось обработать картинку')}
      };
      inp.append(B(f.k==='sideImg'?'Добавить изображение':'Выбрать картинку','',()=>fi.click()),fi);
    }
    const rs=h('button','icon-btn th-reset','↺');rs.type='button';rs.title='Сбросить';
    rs.onclick=()=>{draft[f.k]=DEF[f.k];sync()};
    r.append(lb,inp,rs);p.append(r);rows.push({r,inp,f});
  });
  const act=h('div','th-acts');
  act.append(
    B('Применить','primary',()=>applyDraft()),
    B('Сохранить как…','',()=>{
      const n=(prompt('Название темы','Моя тема')||'').trim().slice(0,40);if(!n)return;
      const s=load();if(s.s.length>=30){toast('Максимум 30 тем');return}
      s.s.push({id:String(Date.now()),n,t:clean(draft)});if(save(s))renderList();
    }),
    B('Сбросить все настройки','',()=>{draft={...DEF};sync()}),
    B('Убрать тему','',()=>{
      const s=load();if(scope==='g')s.g=null;else if(selected)delete s.c[selected.id];
      if(save(s)){applyAll();closeStudio();toast('Тема убрана')}
    })
  );
  p.append(act);
  p.append(h('div','th-sub','Эффекты'));
  const fx=h('div','toggle-row');
  const fxText=h('div');fxText.append(h('b','','Частицы при удалении'),h('div','hint','Отключи, если хочешь удалять сообщения без разлетающихся частиц.'));
  const fxToggle=h('input');fxToggle.type='checkbox';fxToggle.checked=deletionParticlesEnabled();
  fxToggle.onchange=()=>{let saved=true;try{localStorage.setItem('zero_delete_particles',fxToggle.checked?'1':'0')}catch(e){saved=false}
    if(!fxToggle.checked)removeParticleLayer();
    toast(saved?(fxToggle.checked?'Частицы включены':'Частицы отключены'):'Не удалось сохранить настройку')};
  fx.append(fxText,fxToggle);p.append(fx);
  p.append(h('div','th-sub','Мои темы'));
  const lst=h('div','th-list');p.append(lst);
  function renderList(){
    lst.innerHTML='';const s=load();
    if(!s.s.length){lst.append(h('div','muted','Пока нет сохранённых тем'))}
    s.s.forEach(it=>{
      const row=h('div','it');row.append(h('span','',it.n));
      row.append(
        B('Открыть','',()=>{draft={...it.t};sync()}),
        B('Файл','',()=>exportFile(it.n,it.t)),
        B('Ссылка','',()=>{
          const L=linkFor(it.t);
          const done=()=>toast(L.hadImg?'Ссылка скопирована (без фоновой картинки — отправь файлом)':'Ссылка скопирована');
          if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(L.url).then(done,()=>prompt('Скопируй ссылку',L.url));else prompt('Скопируй ссылку',L.url);
        }),
        B('✕','',()=>{if(!confirm('Удалить тему «'+it.n+'»?'))return;const s2=load();s2.s=s2.s.filter(z=>z.id!==it.id);if(save(s2))renderList()})
      );
      lst.append(row);
    });
  }
  renderList();
  p.append(h('div','th-sub','Обмен темами'));
  const imp=h('div','th-acts'),ifile=h('input');ifile.type='file';ifile.accept='.zerotheme,.json,application/json';ifile.hidden=true;
  ifile.onchange=async()=>{
    const f=ifile.files&&ifile.files[0];ifile.value='';if(!f)return;
    if(f.size>1000000){toast('Файл слишком большой');return}
    try{const t=parseImport(await f.text());draft=t;sync();toast('Тема загружена в предпросмотр. Нажми «Применить», если нравится')}catch(e){toast('Файл темы повреждён или небезопасен')}
  };
  imp.append(
    B('Импорт из файла','',()=>ifile.click()),
    B('Вставить ссылку','',()=>{
      const v=prompt('Вставь ссылку или код темы');if(!v)return;
      try{draft=parseImport(v);sync();toast('Тема загружена в предпросмотр. Нажми «Применить», если нравится')}catch(e){toast('Ссылка не похожа на тему ZERO')}
    }),
    B('Отправить текущую файлом','',()=>exportFile('ZERO тема',clean(draft))),ifile
  );
  p.append(imp);
  p.append(h('div','muted','Темы личные: другой человек применит присланную тему только сам.'));
  document.body.append(ov);sync();
}
function chatName(id){
  if(me&&Number(id)===Number(me.id))return 'Сохранённое';
  const u=users.find(x=>String(x.id)===String(id))||chats.find(x=>String(x.id)===String(id));
  return u?nm(u):'Чат '+id;
}
// Если у чатов есть свои темы, глобальная их не перезаписывает без подтверждения
function applyDraft(){
  const st=load(),t=clean(draft);
  if(scope==='c'){if(!selected)return;st.c[selected.id]=t;if(save(st)){applyAll();closeStudio();toast('Тема чата применена')}return}
  const pers=Object.keys(st.c);
  const done=(mode,ids)=>{
    st.g=t;if(mode==='replace')st.c={};else if(mode==='pick')(ids||[]).forEach(i=>delete st.c[i]);
    if(save(st)){applyAll();closeStudio();toast('Тема применена ко всем чатам')}
  };
  if(!pers.length)return done('keep');
  const o=h('div','sheet');o.style.zIndex=30;const bg=h('div','sheet-bg'),p=h('div','panel th-panel');o.append(bg,p);
  const kill=()=>o.remove();bg.onclick=kill;
  p.append(h('b','','У некоторых чатов своя тема'),h('p','muted','Что сделать с персональными темами?'));
  const acts=h('div','th-acts');
  acts.append(
    B('Оставить персональные','primary',()=>{kill();done('keep')}),
    B('Заменить глобальной','',()=>{kill();done('replace')}),
    B('Выбрать чаты вручную','',()=>{
      p.innerHTML='';p.append(h('b','','Заменить тему у выбранных чатов'));
      const list=h('div','th-list'),checks=[];
      pers.forEach(id=>{const lb=h('label'),cb=h('input');cb.type='checkbox';lb.append(cb,h('span','',chatName(id)));list.append(lb);checks.push([id,cb])});
      p.append(list,B('Готово','primary',()=>{kill();done('pick',checks.filter(c=>c[1].checked).map(c=>c[0]))}));
    })
  );
  p.append(acts);document.body.append(o);
}
/* кнопки входа */
const pal='<svg class="ic" viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.8-.8 1.8-1.7 0-.5-.2-.9-.5-1.2-.3-.3-.5-.7-.5-1.2 0-.9.8-1.7 1.7-1.7H17a4 4 0 0 0 4-4c0-4.4-4-8.2-9-8.2z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10.5" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/></svg>';
const mk=(id,fn)=>{const b=h('button','icon-btn');b.id=id;b.type='button';b.title='Тема ZERO';b.setAttribute('aria-label','Тема ZERO');b.innerHTML=pal;b.onclick=fn;return b};
const sideTop=document.querySelector('.side-top');if(sideTop)sideTop.append(mk('themeBtn',()=>openStudio('g')));
const dh=document.querySelector('.dhead');if(dh){const b=mk('themeChatBtn',()=>openStudio(selected?'c':'g'));b.style.marginLeft='auto';dh.append(b)}
applyAll();
})();
</script></body></html>"""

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
    return PAGE, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}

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
      WHERE m.receiver_id=? AND m.id>? AND m.id<=? ORDER BY m.id ASC LIMIT 50""",(uid,after_id,cursor)).fetchall()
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

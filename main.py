"""
ZERO 1.0 — Reborn
Layero / Gunicorn / Flask
Application Entry Point
"""

import os
import logging

from importlib.util import find_spec


# ============================================================
# LOGGING
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | ZERO | %(levelname)s | %(message)s"
)

logger = logging.getLogger("ZERO")


# ============================================================
# APPLICATION LOADER
# ============================================================

def load_application():

    logger.info("Запуск ZERO Messenger")

    if find_spec("app_chatfix") is not None:

        logger.info("Загрузка app_chatfix.py")

        from app_chatfix import app as application

    elif find_spec("app") is not None:

        logger.warning(
            "app_chatfix.py не найден. Используется app.py"
        )

        from app import app as application

    else:

        raise RuntimeError(
            "Не найден основной файл приложения ZERO: "
            "app_chatfix.py или app.py"
        )

    if not callable(application):

        raise RuntimeError(
            "Основной модуль не содержит WSGI-приложение app"
        )

    return application


# ============================================================
# WSGI APPLICATION
# ============================================================

app = load_application()

application = app

logger.info("ZERO Messenger успешно загружен")


# ============================================================
# LOCAL DEVELOPMENT
# ============================================================

if __name__ == "__main__":

    host = os.environ.get("ZERO_HOST", "127.0.0.1")

    port = int(os.environ.get("PORT", "5000"))

    logger.info("ZERO запущен на %s:%s", host, port)

    app.run(
        host=host,
        port=port,
        debug=False,
        threaded=True
    )

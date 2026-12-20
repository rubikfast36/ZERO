"""
ZERO v0.20 — Aurora
Layero / Gunicorn entry point.
"""

import os

from app_chatfix import app


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=False,
        threaded=True,
    )

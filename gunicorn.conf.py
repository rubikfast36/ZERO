import os


bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"

worker_class = "gthread"

workers = max(
    1,
    int(os.environ.get("WEB_CONCURRENCY", "1"))
)

threads = max(
    2,
    int(os.environ.get("GUNICORN_THREADS", "8"))
)

timeout = 180

graceful_timeout = 30

keepalive = 5

max_requests = 3000

max_requests_jitter = 300

accesslog = "-"

errorlog = "-"

loglevel = "info"

capture_output = True

preload_app = False

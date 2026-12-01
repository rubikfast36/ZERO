"""Layero/Gunicorn entry point for ZERO."""

# Prefer the patched chat-race-fix file if it is present in the repository.
# Otherwise use the normal app.py module.
try:
    from app_chatfix import app
except ModuleNotFoundError as exc:
    if exc.name != "app_chatfix":
        raise
    from app import app

# Expose the Flask WSGI object as main:app for Gunicorn.

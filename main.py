"""Layero/Gunicorn entry point for the modular ZERO application."""

# Layero starts this module as main:app. Keep the modular Flask app as the
# single source of truth for templates/, static/css/ and static/js/.
from app import app

# Expose the Flask WSGI object as main:app for Gunicorn.

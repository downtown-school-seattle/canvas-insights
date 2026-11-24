"""Entry point for gunicorn: ``gunicorn main:app``."""

from insights import create_app

app = create_app()

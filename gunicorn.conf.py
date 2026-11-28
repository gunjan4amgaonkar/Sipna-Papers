"""Server settings. gunicorn reads this file by itself, so the long timeout applies even if the
hosting 'Start Command' is just `gunicorn app:app`. Without it gunicorn's default 30 seconds would
cut off uploads that wait for the AI and show a bare 'Internal Server Error'."""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '10000')}"
workers = 1
threads = 6
timeout = 120
graceful_timeout = 30
keepalive = 5

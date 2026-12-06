"""Settings. Everything secret comes from environment variables - nothing is hard-coded."""
import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


class Config:
    # Neon (or any Postgres) connection string. Empty => a local SQLite file, for testing on your laptop.
    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
    SQLITE_PATH = os.environ.get("SQLITE_PATH", "local.db")

    SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODELS = [m.strip().strip(".").strip() for m in os.environ.get("GEMINI_MODELS", "").split(",") if m.strip().strip(".").strip()]

    # Optional: address of your own ai-image-detector server (`aidetect api`), e.g. https://my-detector.hf.space
    # Empty = not used. It can only reject together with the Gemini reader's own "looks generated" (see aicheck.py).
    AI_DETECTOR_URL = os.environ.get("AI_DETECTOR_URL", "").strip()
    AI_DETECTOR_MIN = float(os.environ.get("AI_DETECTOR_MIN", "0.9") or 0.9)

    MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 40)
    UPLOADS_PER_HOUR_PER_IP = _int("UPLOADS_PER_HOUR_PER_IP", 40)
    UPLOADS_PER_HOUR_TOTAL = _int("UPLOADS_PER_HOUR_TOTAL", 300)
    AI_CALLS_PER_DAY = _int("AI_CALLS_PER_DAY", 300)

    # Long uploads (a PDF with many papers) are processed in the background while the student's page
    # keeps asking "done yet?". Needed on the real site; local testing keeps the simple one-step flow.
    ASYNC_UPLOADS = _flag("ASYNC_UPLOADS", bool(os.environ.get("DATABASE_URL", "").strip()))

    # Optional: lets /healthz?ai=1&token=<this> (AI test calls) work without signing in to the team area.
    HEALTH_TOKEN = os.environ.get("HEALTH_TOKEN", "").strip()
    ADMIN_SESSION_HOURS = _int("ADMIN_SESSION_HOURS", 8)          # a team sign-in ends by itself after this long
    SEARCHES_PER_MINUTE_PER_IP = _int("SEARCHES_PER_MINUTE_PER_IP", 300)   # searches that hit the database

    # Optional contact details for the Contact page. Each card stays hidden until its value is set.
    # CONTACT_WHATSAPP takes a group invite link (https://chat.whatsapp.com/...) or a phone number with country code.
    CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "").strip()
    CONTACT_WHATSAPP = os.environ.get("CONTACT_WHATSAPP", "").strip()

    SEED_ON_START = _flag("SEED_ON_START", True)
    DEBUG = _flag("FLASK_DEBUG", False)

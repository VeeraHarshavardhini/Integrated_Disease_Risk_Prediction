"""Vercel entrypoint: exposes the FastAPI app and makes sure the tables exist on cold start."""

from backend.main import app  # noqa: F401  (Vercel loads the `app` variable)
from backend.database import init_db

try:
    init_db()  # idempotent: creates tables + seeds preset locations if missing
except Exception as exc:  # keep the site up; the real error shows in the Vercel logs
    print(f"init_db failed on startup: {exc!r}")

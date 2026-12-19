"""FastAPI application entrypoint serving REST APIs and frontend pages."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.database import init_db
from backend.routes import (
    alerts_routes,
    auth_routes,
    history_routes,
    prediction_routes,
    profile_routes,
    weather_routes,
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite tables and preset locations on startup."""
    init_db()
    yield


app = FastAPI(
    title="Integrated Disease Risk Prediction and Early Warning System Using Climate, Environmental and Epidemiological Data",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_static_cache(request, call_next):
    """No-cache only for HTML pages. JS/CSS are cache-busted with ?v=N in the HTML."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith(".html"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response


# Register API routers
app.include_router(auth_routes.router)
app.include_router(weather_routes.router)
app.include_router(prediction_routes.router)
app.include_router(alerts_routes.router)
app.include_router(history_routes.router)
app.include_router(profile_routes.router)


@app.get("/api/health")
def health_check():
    """Simple health probe."""
    return {"status": "ok"}


# Serve frontend assets & individual HTML pages
if FRONTEND_DIR.exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_DIR / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(FRONTEND_DIR / "js")), name="js")
    assets_dir = FRONTEND_DIR / "assets"
    try:
        assets_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass  # read-only host (Vercel); the folder is optional
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    PAGE_FILES = [
        "index.html",
        "login.html",
        "register.html",
        "dashboard.html",
        "prediction.html",
        "monitoring.html",
        "alerts.html",
        "history.html",
        "profile.html",
        "about.html",
    ]

    @app.get("/", include_in_schema=False)
    def serve_landing():
        return FileResponse(FRONTEND_DIR / "index.html")

    for _page in PAGE_FILES:
        def _make_route(page_name: str):
            def _serve_page():
                return FileResponse(FRONTEND_DIR / page_name)
            return _serve_page

        app.add_api_route(
            f"/{_page}",
            _make_route(_page),
            methods=["GET"],
            include_in_schema=False,
        )
"""FastAPI app: JSON API under /api, plus the built frontend and saved photos."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .routers import cards, deals, identify, prices, settings

app = FastAPI(title="Card Tracker", docs_url="/api/docs", openapi_url="/api/openapi.json")

# Allow the Vite dev server during development; the built app is same-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://.*:(5173|8443)",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(identify.router, prefix="/api")
app.include_router(cards.router, prefix="/api")
app.include_router(prices.router, prefix="/api")
app.include_router(deals.router, prefix="/api")
app.include_router(settings.router, prefix="/api")

config.PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/photos", StaticFiles(directory=config.PHOTOS_DIR), name="photos")

if config.FRONTEND_DIST.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=config.FRONTEND_DIST / "assets"),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = config.FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(config.FRONTEND_DIST / "index.html")

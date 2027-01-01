"""Serve the store alongside the existing API, after its routes."""
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.main import app
from backend.profiles import router

app.include_router(router)

PUBLIC = Path(__file__).resolve().parents[1] / "frontend" / "public"


@app.get("/basket", include_in_schema=False)
@app.get("/", include_in_schema=False)
def storefront():
    return FileResponse(PUBLIC / "index.html")


(PUBLIC / "images").mkdir(exist_ok=True)
app.mount("/images", StaticFiles(directory=PUBLIC / "images", check_dir=False), name="photos")
app.mount("/store", StaticFiles(directory=PUBLIC), name="store")


@app.get("/analytics", include_in_schema=False)
def analytics():
    return FileResponse(PUBLIC / "analytics.html")

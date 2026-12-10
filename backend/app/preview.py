"""同源提供已经构建的前端和 API。"""

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT
from .main import app

dist = ROOT / "frontend/dist"
app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")


@app.get("/")
@app.get("/login")
@app.get("/activate")
@app.get("/users")
@app.get("/files")
@app.get("/recent")
@app.get("/trash")
@app.get("/groups")
@app.get("/permissions")
@app.get("/storage")
@app.get("/logs")
@app.get("/profile")
@app.get("/reporting")
@app.get("/reporting/admin")
@app.get("/intelligence/admin")
@app.get("/intelligence/games/{game_id}")
def frontend():
    return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/{asset}")
def public_asset(asset: str):
    if asset not in {"mark.svg", "security.webp"}:
        raise HTTPException(404)
    return FileResponse(dist / asset)

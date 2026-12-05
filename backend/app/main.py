"""AuditPilot AI backend entry point.  Run:  uvicorn app.main:app --reload --port 8000"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.api.routes import router
from app.database import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed.ensure_seeded()
    yield


app = FastAPI(title="AuditPilot AI", version="1.0", lifespan=lifespan,
              description="Agentic audit assistant prototype. Fictional data; not a certified audit tool.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"detail": f"Unexpected server error ({type(exc).__name__}). The action was not completed."})


# Serve the built React app (frontend/dist) so a single `uvicorn` command runs everything.
if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = config.FRONTEND_DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(config.FRONTEND_DIST / "index.html")

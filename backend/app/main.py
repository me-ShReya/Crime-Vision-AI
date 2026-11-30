"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, worker
from .config import PROJECT_DIR, settings
from .db import init_db
from .deps import get_db
from .routers import analyze, auth, cases, evidence, intelligence, reports, system

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("crimevision")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    swept = worker.sweep_interrupted()
    if swept:
        log.warning("recovered %s interrupted job(s)", swept)
    if settings.worker_enabled:
        worker.start()
    log.info(
        "%s %s ready (demo_mode=%s, worker=%s)",
        settings.app_name,
        __version__,
        settings.demo_mode,
        "enabled" if settings.worker_enabled else "external",
    )
    try:
        yield
    finally:
        worker.stop()


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "Investigative decision support for forensic media. "
        "Every output is a lead for human review, not a determination."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (auth, cases, evidence, analyze, intelligence, reports, system):
    app.include_router(module.router, prefix=settings.api_prefix)


@app.get("/health", include_in_schema=False)
def root_health(db: Session = Depends(get_db)):
    """Unprefixed liveness probe, as specified in the API contract.

    ``health`` takes an injected session in the prefixed route; calling it
    directly without one would pass FastAPI's ``Depends`` marker as the
    session and silently report the database as down.
    """
    from .routers.system import health

    return health(db)


@app.get("/api")
def api_index() -> dict:
    return {
        "name": settings.app_name,
        "version": __version__,
        "docs": "/docs",
        "disclaimer": (
            "Outputs are decision support only and must be reviewed by a "
            "qualified examiner."
        ),
    }


class _SPAStaticFiles(StaticFiles):
    """Serve built assets, but hand client-side routes to ``index.html``.

    Without this, a hard refresh on ``/cases/12`` hits StaticFiles directly and
    returns a 404 before React Router gets a chance to run. Paths with a file
    extension are left alone so a genuinely missing asset still 404s.
    """

    async def get_response(self, path: str, scope):  # noqa: ANN001, ANN201
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if (
                exc.status_code == 404
                and scope.get("method") == "GET"
                and "." not in Path(path).name
            ):
                return FileResponse(
                    Path(self.directory) / "index.html", media_type="text/html"
                )
            raise


# Serve a built frontend if one exists; in development Vite proxies /api.
_dist = Path(PROJECT_DIR) / "frontend" / "dist"
if _dist.exists():
    app.mount("/", _SPAStaticFiles(directory=str(_dist), html=True), name="frontend")

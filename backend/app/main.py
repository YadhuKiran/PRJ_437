"""FastAPI entrypoint. Existing API + additive AI routes.

Replit demo: serves the built frontend (frontend/dist) from the same port
so one Repl = full demo. API stays under /api/*; all other GETs fall back
to index.html (SPA). Local dev (vite on :5173 + uvicorn on :8000) unaffected.
"""
import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .database import Base, engine, ensure_case_message_columns, ensure_report_columns, ensure_risk_assessment_columns, ensure_user_columns
from .logging_config import configure_logging
from .routers import auth as auth_router
from .routers import reports as reports_router
from .routers import ai_analysis as ai_router
from .routers import ai_status as ai_status_router
from .routers import resources as resources_router
from .routers import case_lifecycle as lifecycle_router
from .routers import admin_insights as admin_insights_router
from .routers import case_actions as case_actions_router
from .routers import db_inspector as db_inspector_router
from .routers import exports as exports_router
from .routers import evaluation as evaluation_router


def _init_db():
    """Create tables best-effort. Never crash boot: a 500 on first request
    beats a crash loop (Replit restarts an exited process forever)."""
    try:
        Base.metadata.create_all(bind=engine)
        ensure_user_columns()
        ensure_report_columns()
        ensure_risk_assessment_columns()
        ensure_case_message_columns()
    except Exception as e:
        print(f"WARN: create_all failed ({e!r}); API will boot anyway")


app = FastAPI(title="Domestic Violence Reporting Platform (+ AI risk assessment)")


@app.on_event("startup")
def _startup_init_db():
    configure_logging()
    _init_db()
    from .config import is_dev_secret, is_production, validate_prod_config, RETENTION_DAYS
    from .database import SessionLocal
    from .retention import purge_expired_closed_reports

    db = SessionLocal()
    try:
        if is_production():
            validate_prod_config(db)
        elif is_dev_secret():
            print("WARN: JWT_SECRET is a dev default — set a strong secret in env/Replit Secrets")
        if RETENTION_DAYS > 0:
            purge_expired_closed_reports(db)
    finally:
        db.close()


_init_db()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router.router)
app.include_router(reports_router.router)
app.include_router(ai_router.router)
app.include_router(ai_status_router.router)
app.include_router(resources_router.router)
app.include_router(lifecycle_router.router)
app.include_router(admin_insights_router.router)
app.include_router(case_actions_router.router)
app.include_router(db_inspector_router.router)
app.include_router(exports_router.router)
app.include_router(evaluation_router.router)


@app.get("/api/health")
def health():
    from .config import AI_PROVIDER, JEV_MODEL, jev_credentials, is_dev_secret
    from .crypto import get_fernet
    key, host = jev_credentials()
    backend = engine.url.get_backend_name()
    db_backend = "postgres" if backend == "postgresql" else "sqlite"
    try:
        enc_enabled = get_fernet() is not None
    except Exception:
        enc_enabled = False
    return {
        "status": "ok",
        "ai_provider": AI_PROVIDER,
        "ai_model": JEV_MODEL,
        "jev_configured": bool(key),
        "jev_host": host,
        "dev_secret": is_dev_secret(),
        "db_backend": db_backend,
        "encryption_enabled": enc_enabled,
    }


# ---- Single-service static hosting for Replit (no-op locally if dist missing) ----
# Guard BOTH dist/ and dist/assets: StaticFiles raises at import time if the
# directory is missing, which would exit uvicorn instantly -> Replit crash loop.
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_ASSETS = _DIST / "assets"
if _DIST.is_dir() and (_DIST / "index.html").is_file():
    if _ASSETS.is_dir():
        app.mount("/assets", StaticFiles(directory=_ASSETS), name="assets")
    else:
        print(f"WARN: {_ASSETS} missing; serving index.html without /assets")

    @app.get("/", include_in_schema=False)
    def _root():
        return FileResponse(_DIST / "index.html")

    @app.get("/{path:path}", include_in_schema=False)
    def _spa(path: str):
        # Never shadow the API.
        if path.startswith("api/"):
            return {"detail": "Not found"}
        candidate = _DIST / path
        if path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")

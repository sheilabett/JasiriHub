import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import errors
from app.config import settings
from app.db import get_engine
from app.routers import auth, business, catalogue, enquiries, platform, signup, webhooks, whatsapp

logging.basicConfig(level=settings.log_level.upper())


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Optionally run the WhatsApp worker inside this process (single-instance hosting)."""
    stop = threading.Event()
    thread = None
    if settings.worker_inline and settings.database_url:
        from sqlalchemy.orm import sessionmaker

        from app.whatsapp import worker

        factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
        thread = threading.Thread(target=worker.run_forever, args=(factory, stop), name="worker", daemon=True)
        thread.start()
    try:
        yield
    finally:
        stop.set()
        if thread:
            thread.join(timeout=5)


_production = settings.app_env == "production"
app = FastAPI(
    lifespan=lifespan,
    # The interactive docs advertise every endpoint; keep them for local development only.
    docs_url=None if _production else "/docs",
    redoc_url=None,
    openapi_url=None if _production else "/openapi.json",
    title=settings.app_name,
    version="0.1.0",
    description="JasiriHub business automation API",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=False,  # auth uses Authorization headers, never cookies
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After"],
)

errors.install(app)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith(("/api/v1/auth/", "/api/v1/platform/")):
        response.headers["Cache-Control"] = "no-store"  # tokens must never be cached
    return response


app.include_router(enquiries.router)
app.include_router(auth.router)
app.include_router(platform.router)
app.include_router(signup.router)
app.include_router(business.router)
app.include_router(catalogue.router)
app.include_router(webhooks.router)
app.include_router(whatsapp.router)


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Liveness endpoint. It deliberately does not claim the database is ready."""
    return {
        "status": "ok",
        "service": "jasirihub-api",
        "environment": settings.app_env,
    }


@app.get("/ready", tags=["operations"])
def ready(response: Response) -> dict[str, str]:
    """Readiness endpoint: confirms the database is configured and reachable."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "unreachable"}
    return {"status": "ready", "database": "ok"}


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": settings.app_name, "docs": "/docs", "health": "/health"}

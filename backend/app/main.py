import logging
import re
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

import app.models  # noqa: F401
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.database.migrate import upgrade_database
from app.database.seed import seed_initial_data
from app.database.session import SessionLocal

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger("bankflow.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.APP_ENV.lower() == "production" and (errors := settings.production_config_errors()):
        raise RuntimeError("Refusing to start in production: " + "; ".join(errors))
    upgrade_database()
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="PrismBI — open-source business intelligence",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_log(request: Request, call_next):
    """Give each request an id and log its outcome. Query strings and share tokens are not logged."""
    supplied = request.headers.get("x-request-id", "")
    request_id = supplied if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", supplied) else uuid.uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    path = re.sub(r"(/shared/)[^/]+", r"\1***", request.url.path)
    if path != "/health":
        logger.info(
            "request id=%s method=%s path=%s status=%s ms=%.0f",
            request_id, request.method, path, response.status_code, (time.perf_counter() - started) * 1000,
        )
    return response


@app.exception_handler(Exception)
async def global_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred. Please contact your administrator."},
    )


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
    finally:
        db.close()
    return {"status": "healthy", "service": "bankflow-backend"}


app.include_router(api_router, prefix="/api/v1")

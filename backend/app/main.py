import asyncio
import os
import logging
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.logging import setup_logging
from app.core.monitoring import setup_monitoring
from app.core.middleware import RequestIdMiddleware, SecurityHeadersMiddleware
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.core.database import get_db
from app.api.v1.api import api_router
from app.db.seed_data import seed_demo_data
from app.core.database import AsyncSessionLocal
from app.services import dispatch_service, order_maintenance
from app.services.otp_service import otp_service
from app.services.payment_reconciliation import reconcile_gateway

setup_logging(log_level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
logger = logging.getLogger(__name__)


DISPATCH_SWEEP_SECONDS = 5
HOUSEKEEPING_EVERY_CYCLES = 12  # about once a minute


async def dispatch_loop() -> None:
    """Expire unanswered driver offers and keep unassigned trips moving to the next driver.

    About once a minute it also releases stock held by unpaid online orders and clears expired OTP codes.
    """
    cycle = 0
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await dispatch_service.run_cycle(db)
        except Exception:
            logger.exception("Dispatch cycle failed; retrying")

        cycle += 1
        if cycle % HOUSEKEEPING_EVERY_CYCLES == 0:
            try:
                async with AsyncSessionLocal() as db:
                    await order_maintenance.expire_unpaid_orders(db)
                    await otp_service.cleanup_expired_otps(db)
            except Exception:
                logger.exception("Housekeeping failed; retrying")

        await asyncio.sleep(DISPATCH_SWEEP_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_monitoring()
    logger.info("Starting MaterialHub API [env=%s, version=%s]", settings.ENVIRONMENT, settings.VERSION)

    if settings.ENVIRONMENT == "development" and settings.AUTO_SEED_DEV_DATA:
        logger.info("Development environment: checking/running development seed data...")
        await seed_demo_data()
    else:
        logger.info(
            "Environment '%s': automatic demo data seeding is inactive. Migrations managed via Alembic.",
            settings.ENVIRONMENT,
        )

    sweeper = asyncio.create_task(dispatch_loop())
    async def reconcile_loop():
        while True:
            try:
                async with AsyncSessionLocal() as db:
                    await reconcile_gateway(db)
            except Exception:
                logger.exception("Payment reconciliation pass failed")
            await asyncio.sleep(60)

    reconciler = asyncio.create_task(reconcile_loop())
    try:
        yield
    finally:
        sweeper.cancel()
        reconciler.cancel()
        await asyncio.gather(sweeper, reconciler, return_exceptions=True)
        logger.info("Shutting down MaterialHub API cleanly.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="MaterialHub B2B Construction Materials Aggregator & Logistics Backend API",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs" if (settings.DEBUG or settings.DOCS_ENABLED) else None,
    redoc_url=f"{settings.API_V1_STR}/redoc" if (settings.DEBUG or settings.DOCS_ENABLED) else None,
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)


@app.exception_handler(RequestValidationError)
async def sanitized_validation_error(_request, exc: RequestValidationError):
    # Validation errors can contain passwords, recovery codes, and uploaded
    # application data in Pydantic's `input` and `ctx` fields.
    return JSONResponse(status_code=422, content={
        'detail': [{'loc': list(error['loc']), 'msg': error['msg'], 'type': error['type']} for error in exc.errors()]
    })

app.add_middleware(RequestIdMiddleware)

app.add_middleware(SecurityHeadersMiddleware)

if settings.ALLOWED_HOSTS and settings.ALLOWED_HOSTS != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.ALLOWED_HOSTS)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

class CatalogMedia(StaticFiles):
    async def get_response(self, path, scope):
        # Only serve names generated by the catalogue uploader. Legacy KYC files
        # can be read through the authenticated review endpoints.
        if path.lower().startswith("proof_") or not re.fullmatch(
            r"[a-zA-Z0-9_-]{0,30}_[0-9a-f]{8}\.(?:png|jpe?g|webp|gif)", path
        ):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)


os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", CatalogMedia(directory="uploads"), name="uploads")

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Health"])
async def root_health():
    """Liveness probe: basic service status."""
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
    }


@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
async def detailed_health(db: AsyncSession = Depends(get_db)):
    """Readiness probe: verifies database connectivity."""
    db_status = "healthy"
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("Database health check failed: %s", exc)
        db_status = "unhealthy"

    return JSONResponse(status_code=200 if db_status == "healthy" else 503, content={
        "status": "healthy" if db_status == "healthy" else "degraded",
        "database": db_status,
        "environment": settings.ENVIRONMENT,
        "version": settings.VERSION,
        "rate_limiting": "enabled" if settings.RATE_LIMIT_ENABLED else "disabled",
    })

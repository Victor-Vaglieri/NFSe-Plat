import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Import models so SQLAlchemy registry knows all of them (zero runtime DDL!)
import app.models.api_key  # noqa: F401
import app.models.auth_session  # noqa: F401
import app.models.contract  # noqa: F401
import app.models.invitation  # noqa: F401
import app.models.invoice  # noqa: F401
import app.models.report  # noqa: F401
import app.models.service_order  # noqa: F401
import app.models.tenant  # noqa: F401
import app.models.user  # noqa: F401
from app.api import auth, billing, contracts, integration, invoices, reports, service_orders, tenants
from app.core.config import settings


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="API for the NFSe SaaS Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-API-KEY"],
    expose_headers=["X-Total-Count", "Content-Disposition"],
)

# Public /uploads static mount intentionally removed (H1): documents are served via
# authenticated tenant-scoped download endpoints only.

app.include_router(auth.router, prefix=f"{settings.API_V1_STR}/auth", tags=["auth"])
app.include_router(invoices.router, prefix=f"{settings.API_V1_STR}/invoices", tags=["invoices"])
app.include_router(integration.router, prefix=f"{settings.API_V1_STR}/integration", tags=["erp-integration"])
app.include_router(contracts.router, prefix=f"{settings.API_V1_STR}/contracts", tags=["contracts"])
app.include_router(service_orders.router, prefix=f"{settings.API_V1_STR}/service-orders", tags=["service_orders"])
app.include_router(billing.router, prefix=f"{settings.API_V1_STR}/billing", tags=["billing"])
app.include_router(reports.router, prefix=f"{settings.API_V1_STR}/reports", tags=["reports"])
app.include_router(tenants.router, prefix=f"{settings.API_V1_STR}/tenant", tags=["tenant"])


@app.get("/")
def read_root():
    return {"message": "Welcome to the NFSe SaaS API"}


@app.get("/health")
def health_check():
    return {"status": "ok"}

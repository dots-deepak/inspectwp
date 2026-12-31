"""FastAPI application entry point for the common backend core."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.server import router as server_router
from app.api.security import router as security_router
from app.api.dns import router as dns_router
from app.api.cms import router as cms_router
from app.api.seo import router as seo_router
from app.api.content import router as content_router
from app.api.plugins import router as plugins_router
from app.api.themes import router as themes_router
from app.core.models import HealthResponse


app = FastAPI(title="Inspect-WP API", version="1.0", docs_url="/docs", redoc_url=None)
app.include_router(server_router)
app.include_router(security_router)
app.include_router(dns_router)
app.include_router(cms_router)
app.include_router(seo_router)
app.include_router(content_router)
app.include_router(plugins_router)
app.include_router(themes_router)


@app.exception_handler(RequestValidationError)
async def request_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "invalid_request",
                "message": "Request validation failed.",
            }
        },
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="inspect-wp-backend", api_version="1.0")

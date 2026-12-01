"""FastAPI 应用入口，只负责装配。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError, translate_http_exception
from app.core.logging import configure_logging, get_logger
from app.core.request_context import (
    RequestContextMiddleware,
    get_request_id,
    request_id_ctx,
)
from app.core.response import ApiErrorData, success_response
from app.db.session import dispose_engine

settings = get_settings()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging(logging.DEBUG if settings.debug else logging.INFO)
    logger.info("application_started", environment=settings.app_env)
    yield
    await dispose_engine()
    logger.info("application_stopped")


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(RequestContextMiddleware, header_name=settings.request_id_header)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "Last-Event-ID",
        settings.request_id_header,
    ],
    expose_headers=[settings.request_id_header],
)
app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/")
async def root():
    return success_response(
        {
            "service": settings.app_name,
            "docs": "/docs",
            "health": f"{settings.api_prefix}/health/ready",
        }
    )


def _error_response(error: AppError) -> JSONResponse:
    payload = ApiErrorData(
        error_code=error.error_code,
        retryable=error.retryable,
        details=error.details,
        trace_id=get_request_id(),
    )
    return JSONResponse(
        status_code=error.status_code,
        content={
            "code": error.status_code,
            "message": error.message,
            "data": jsonable_encoder(payload.model_dump(mode="json")),
        },
    )


@app.exception_handler(AppError)
async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
    return _error_response(exc)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    safe_errors = []
    for error in exc.errors():
        item = dict(error)
        if "ctx" in item:
            item["ctx"] = {
                key: str(value) if isinstance(value, Exception) else value
                for key, value in item["ctx"].items()
            }
        safe_errors.append(item)
    details = {"errors": safe_errors}
    return _error_response(
        AppError(
            422,
            ErrorCode.VALIDATION_ERROR,
            "请求参数校验失败",
            details=details,
        )
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(
    _request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    return _error_response(translate_http_exception(exc))


@app.exception_handler(Exception)
async def handle_unknown_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception(
        "unhandled_exception",
        method=request.method,
        path=request.url.path,
        request_id=request_id_ctx.get(),
    )
    return _error_response(AppError(500, ErrorCode.INTERNAL_ERROR, "服务器内部错误"))

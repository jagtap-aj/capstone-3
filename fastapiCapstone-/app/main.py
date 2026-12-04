import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware

from app.db import models as _models
from app.db.database import Base, engine
from app.config import (
	CORS_ALLOWED_HEADERS,
	CORS_ALLOWED_METHODS,
	CORS_ORIGINS,
)
from app.logging_config import configure_logging, safe_device_id
from app.routes.alerts import router as alerts_router
from app.routes.auth import router as auth_router
from app.routes.devices import router as devices_router
from app.routes.health import router as health_router
from app.services.device_service import DeviceAlreadyExistsError, DeviceNotFoundError


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
	configure_logging()
	Base.metadata.create_all(bind=engine)
	yield


app = FastAPI(title="Device API", lifespan=lifespan)
logger = structlog.get_logger(__name__)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
	async def dispatch(self, request: Request, call_next):
		response = await call_next(request)
		response.headers["X-Content-Type-Options"] = "nosniff"
		response.headers["X-Frame-Options"] = "DENY"
		response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
		return response


@app.middleware("http")
async def request_id_middleware(
	request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
	structlog.contextvars.clear_contextvars()
	started = time.perf_counter()
	status_code = 500
	try:
		header = request.headers.get("X-Request-ID")
		request_id = (
			header
			if header and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", header)
			else uuid.uuid4().hex
		)
		structlog.contextvars.bind_contextvars(request_id=request_id)
		response = await call_next(request)
		status_code = response.status_code
		response.headers["X-Request-ID"] = request_id
		return response
	except Exception as error:
		logger.exception("request_failed", error_type=type(error).__name__)
		raise
	finally:
		try:
			route = request.scope.get("route")
			path = getattr(route, "path", None) or request.url.path
			logger.info(
				"request_completed",
				method=request.method,
				path=path,
				status_code=status_code,
				duration_ms=(time.perf_counter() - started) * 1000,
			)
		finally:
			structlog.contextvars.clear_contextvars()


@app.exception_handler(DeviceAlreadyExistsError)
async def device_already_exists_handler(
	request: Request, error: DeviceAlreadyExistsError
) -> JSONResponse:
	logger.warning(
		"device_error",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=409, content={"detail": str(error)})


@app.exception_handler(DeviceNotFoundError)
async def device_not_found_handler(
	request: Request, error: DeviceNotFoundError
) -> JSONResponse:
	logger.warning(
		"device_error",
		error_type=type(error).__name__,
		device_id=safe_device_id(error.device_id),
	)
	return JSONResponse(status_code=404, content={"detail": str(error)})


app.include_router(devices_router)
app.include_router(alerts_router)
app.include_router(health_router)
app.include_router(auth_router)
app.add_middleware(
	CORSMiddleware,
	allow_origins=list(CORS_ORIGINS),
	allow_methods=CORS_ALLOWED_METHODS,
	allow_headers=CORS_ALLOWED_HEADERS,
)
app.add_middleware(SecurityHeadersMiddleware)

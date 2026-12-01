import logging
import sys
from hashlib import sha256
from pathlib import Path

import structlog
from structlog.types import EventDict, WrappedLogger


SENSITIVE_FIELDS = frozenset({"password", "token", "api_key", "authorization", "secret"})


def _keep_safe_fields(
	_logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
	if event_dict.pop("exc_info", None):
		traceback = sys.exc_info()[2]
		frames = []
		while traceback is not None:
			code = traceback.tb_frame.f_code
			frames.append({
				"file": Path(code.co_filename).name,
				"line": traceback.tb_lineno,
				"function": code.co_name,
			})
			traceback = traceback.tb_next
		event_dict["stack_trace"] = frames
	return {
		key: value
		for key, value in event_dict.items()
		if key in (
			"event", "level", "timestamp", "device_id", "request_id",
			"method", "path", "status_code", "duration_ms", "error_type", "stack_trace",
		)
		or key.lower() in SENSITIVE_FIELDS
	}


def redact_sensitive_fields(
	_logger: WrappedLogger, _method_name: str, event_dict: EventDict
) -> EventDict:
	return {
		key: "***" if key.lower() in SENSITIVE_FIELDS else value
		for key, value in event_dict.items()
	}


def configure_logging() -> None:
	logger = logging.getLogger("app")
	if logger.level == logging.NOTSET:
		logger.setLevel(logging.INFO)
	if not logger.handlers:
		handler = logging.StreamHandler()
		handler.setFormatter(logging.Formatter("%(message)s"))
		logger.addHandler(handler)
	logger.propagate = False
	structlog.configure(
		processors=[
			structlog.contextvars.merge_contextvars,
			structlog.stdlib.add_log_level,
			structlog.processors.TimeStamper(fmt="iso", utc=True),
			_keep_safe_fields,
			redact_sensitive_fields,
			structlog.processors.JSONRenderer(),
		],
		logger_factory=structlog.stdlib.LoggerFactory(),
		wrapper_class=structlog.stdlib.BoundLogger,
		cache_logger_on_first_use=False,
	)


def safe_device_id(device_id: str) -> str:
	return sha256(device_id.encode("utf-8", errors="surrogatepass")).hexdigest()

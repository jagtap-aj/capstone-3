import os
import secrets
from pathlib import Path
from typing import MutableMapping
from urllib.parse import urlsplit

import fcntl
from dotenv import dotenv_values, load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
load_dotenv(ENV_FILE, override=False)


def _get_or_create_secret(
	env_file: Path,
	environment: MutableMapping[str, str],
) -> str:
	secret = environment.get("JWT_SECRET_KEY")
	if secret is not None:
		if len(secret) < 32:
			raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
		if env_file.exists():
			os.chmod(env_file, 0o600)
		return secret

	env_file.parent.mkdir(parents=True, exist_ok=True)
	file_descriptor = os.open(
		env_file,
		os.O_CREAT | os.O_RDWR,
		0o600,
	)
	with os.fdopen(file_descriptor, "r+", encoding="utf-8") as file:
		fcntl.flock(file.fileno(), fcntl.LOCK_EX)
		file_values = dotenv_values(env_file)
		secret = file_values.get("JWT_SECRET_KEY")
		if secret is None:
			secret = secrets.token_urlsafe(48)
			file.seek(0, os.SEEK_END)
			if file.tell() > 0:
				file.write("\n")
			file.write(f"JWT_SECRET_KEY={secret}\n")
			file.flush()
			os.fsync(file.fileno())
		if len(secret) < 32:
			raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
		os.chmod(env_file, 0o600)
		environment["JWT_SECRET_KEY"] = secret
		return secret


JWT_SECRET_KEY = _get_or_create_secret(ENV_FILE, os.environ)
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_MINUTES = 30
DEMO_ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD")
DEMO_VIEWER_PASSWORD = os.environ.get("DEMO_VIEWER_PASSWORD")

_DEFAULT_CORS_ORIGINS = (
	"http://localhost:5173",
	"http://127.0.0.1:5173",
)
CORS_ORIGINS = tuple(
	origin.strip()
	for origin in os.environ.get(
		"CORS_ORIGINS",
		",".join(_DEFAULT_CORS_ORIGINS),
	).split(",")
	if origin.strip()
)
for _origin in CORS_ORIGINS:
	_parsed_origin = urlsplit(_origin)
	if (
		_parsed_origin.scheme not in {"http", "https"}
		or not _parsed_origin.netloc
		or _parsed_origin.path
		or _parsed_origin.query
		or _parsed_origin.fragment
		or "*" in _origin
	):
		raise ValueError("CORS_ORIGINS must contain only explicit HTTP(S) origins")
CORS_ALLOWED_METHODS = ["GET", "POST", "PATCH"]
CORS_ALLOWED_HEADERS = ["Authorization", "Content-Type", "X-Request-ID"]

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError

from app.config import JWT_ALGORITHM, JWT_EXPIRATION_MINUTES, JWT_SECRET_KEY


password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash("netpulse-unknown-user-dummy-password")


def hash_password(password: str) -> str:
	return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
	try:
		return password_hash.verify(password, hashed_password)
	except (HashVerificationError, UnknownHashError, TypeError, ValueError):
		return False


def create_access_token(username: str) -> str:
	now = datetime.now(timezone.utc)
	return jwt.encode(
		{
			"sub": username,
			"iat": now,
			"exp": now + timedelta(minutes=JWT_EXPIRATION_MINUTES),
		},
		JWT_SECRET_KEY,
		algorithm=JWT_ALGORITHM,
	)


def decode_access_token(token: str) -> dict[str, Any] | None:
	try:
		payload = jwt.decode(
			token,
			JWT_SECRET_KEY,
			algorithms=[JWT_ALGORITHM],
			options={"require": ["sub", "iat", "exp"]},
		)
	except jwt.InvalidTokenError:
		return None
	return payload

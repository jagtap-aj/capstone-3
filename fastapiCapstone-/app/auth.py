from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.db.models import UserRow
from app.security import decode_access_token


_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
	return HTTPException(
		status_code=status.HTTP_401_UNAUTHORIZED,
		detail="Invalid authentication credentials",
		headers={"WWW-Authenticate": "Bearer"},
	)


def get_current_user(
	credentials: Annotated[
		HTTPAuthorizationCredentials | None,
		Depends(_bearer_scheme),
	],
	session: Annotated[Session, Depends(get_session, scope="function")],
) -> UserRow:
	if credentials is None or credentials.scheme.lower() != "bearer":
		raise _unauthorized()

	payload = decode_access_token(credentials.credentials)
	if payload is None:
		raise _unauthorized()
	username = payload.get("sub")
	if not isinstance(username, str):
		raise _unauthorized()

	user = session.scalar(select(UserRow).where(UserRow.username == username))
	if user is None or not user.is_active:
		raise _unauthorized()
	return user


def require_admin(
	user: Annotated[UserRow, Depends(get_current_user)],
) -> UserRow:
	if user.role != "admin":
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="Administrator role required",
		)
	return user

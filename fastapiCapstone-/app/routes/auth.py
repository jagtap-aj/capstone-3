from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db.database import get_session
from app.db.models import UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password


router = APIRouter(prefix="/auth", tags=["auth"])
logger = structlog.get_logger(__name__)


@router.post("/login", response_model=TokenResponse)
def login(
	login_request: LoginRequest,
	session: Annotated[Session, Depends(get_session, scope="function")],
) -> TokenResponse:
	user = session.scalar(
		select(UserRow).where(UserRow.username == login_request.username)
	)
	stored_hash = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
	password_matches = verify_password(login_request.password, stored_hash)

	if user is None or not user.is_active or not password_matches:
		logger.warning("login_rejected")
		raise HTTPException(
			status_code=status.HTTP_401_UNAUTHORIZED,
			detail="Invalid authentication credentials",
			headers={"WWW-Authenticate": "Bearer"},
		)

	return TokenResponse(access_token=create_access_token(user.username))


@router.get("/me", response_model=UserResponse)
def get_me(
	user: Annotated[UserRow, Depends(get_current_user)],
) -> UserResponse:
	return UserResponse.model_validate(user)

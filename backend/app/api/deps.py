from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token, has_role
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)
VALID_ENVS = {"production", "sandbox", "demo"}


def validate_data_env(
    data_environment: str = Query(default="demo", description="Strictly isolated environment: production | sandbox | demo"),
) -> str:
    env = data_environment.lower().strip()
    if env not in VALID_ENVS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid data_environment '{data_environment}'. Must be one of: production, sandbox, demo.",
        )
    return env


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.get(User, payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
        )
    return user


def require_role(required_role: str):
    def _dep(user: User = Depends(get_current_user)) -> User:
        if not has_role(user.role, required_role):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {required_role}.",
            )
        return user

    return _dep


def get_allowed_store_ids(user: User) -> Optional[list[str]]:
    if user.role in {"owner", "admin"} and not user.store_ids:
        return None
    if user.store_ids:
        return list(user.store_ids)
    return None

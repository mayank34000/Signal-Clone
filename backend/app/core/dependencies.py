import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.user import User


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    unauthorized_error = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None or not credentials.credentials:
        raise unauthorized_error

    try:
        claims = decode_access_token(credentials.credentials)
    except (jwt.PyJWTError, TypeError, ValueError):
        raise unauthorized_error from None

    subject = claims.get("sub")
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not subject.isdecimal()
    ):
        raise unauthorized_error

    try:
        user_id = int(subject)
    except ValueError:
        raise unauthorized_error from None

    if user_id <= 0:
        raise unauthorized_error

    user = db.get(User, user_id)
    if user is None:
        raise unauthorized_error

    return user

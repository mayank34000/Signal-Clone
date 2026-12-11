from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password
from app.models import User
from app.schemas.auth import UserRegistrationRequest, UserRegistrationResponse


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    request: UserRegistrationRequest,
    db: Session = Depends(get_db),
) -> User:
    username_exists = db.scalar(
        select(User.id).where(User.username == request.username)
    )
    phone_number_exists = (
        request.phone_number is not None
        and db.scalar(select(User.id).where(User.phone_number == request.phone_number))
    )

    if username_exists is not None or phone_number_exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or phone number is already registered",
        )

    user = User(
        username=request.username,
        display_name=request.display_name,
        phone_number=request.phone_number,
        password_hash=hash_password(request.password),
    )
    db.add(user)

    try:
        db.commit()
        db.refresh(user)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or phone number is already registered",
        ) from error

    return user

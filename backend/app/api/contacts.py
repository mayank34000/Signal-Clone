from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.contact import Contact
from app.models.user import User
from app.schemas.contacts import ContactCreateRequest, ContactResponse


router = APIRouter(prefix="/api/contacts", tags=["contacts"])


def make_contact_response(contact: Contact, user: User) -> ContactResponse:
    return ContactResponse(
        id=contact.id,
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        phone_number=user.phone_number,
        created_at=contact.created_at,
    )


@router.get("", response_model=list[ContactResponse])
def list_contacts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ContactResponse]:
    rows = db.execute(
        select(Contact, User)
        .join(User, Contact.contact_user_id == User.id)
        .where(Contact.owner_id == current_user.id)
        .order_by(Contact.created_at.desc(), Contact.id.desc())
    ).all()

    return [make_contact_response(contact, user) for contact, user in rows]


@router.post(
    "",
    response_model=ContactResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_contact(
    request: ContactCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ContactResponse:
    target_user = db.scalar(select(User).where(User.username == request.username))
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if target_user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot add yourself as a contact",
        )

    existing_contact = db.scalar(
        select(Contact.id).where(
            Contact.owner_id == current_user.id,
            Contact.contact_user_id == target_user.id,
        )
    )
    if existing_contact is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Contact already exists",
        )

    contact = Contact(owner_id=current_user.id, contact_user_id=target_user.id)
    db.add(contact)

    try:
        db.commit()
        db.refresh(contact)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Contact already exists",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to add contact",
        ) from None

    return make_contact_response(contact, target_user)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    contact = db.scalar(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.owner_id == current_user.id,
        )
    )
    if contact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact not found",
        )

    try:
        db.delete(contact)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to remove contact",
        ) from None

    return Response(status_code=status.HTTP_204_NO_CONTENT)

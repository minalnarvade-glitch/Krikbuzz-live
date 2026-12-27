"""Authentication routes: public fan signup, email login, profile & admin probe."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_admin, get_current_fan, get_current_user
from core.security import create_access_token, get_password_hash, verify_password
from db.models import User, UserRole
from db.session import get_db
from schemas.auth import AuthResponse, LoginRequest, SignupRequest, UserPublic

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _serialize_user(user: User) -> UserPublic:
    return UserPublic(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role.value,
    )


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def signup(request: SignupRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    """
    Public registration endpoint.
    ALWAYS creates a `fan` account — client-supplied role fields are ignored.
    """
    existing_res = await db.execute(select(User.id).where(func.lower(User.email) == request.email))
    if existing_res.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        name=request.name,
        email=request.email,
        hashed_password=get_password_hash(request.password),
        role=UserRole.fan,  # Strictly enforced server-side
        is_active=True,
    )
    db.add(user)
    try:
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role.value,
        name=user.name,
    )
    return AuthResponse(token=token, user=_serialize_user(user))


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)) -> AuthResponse:
    """Authenticate an existing user by email (case-insensitive) and password."""
    res = await db.execute(select(User).where(func.lower(User.email) == request.email))
    user = res.scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(request.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role.value,
        name=user.name,
    )
    return AuthResponse(token=token, user=_serialize_user(user))


@router.get("/me", response_model=UserPublic)
async def get_me(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return the authenticated user's profile."""
    return _serialize_user(current_user)


@router.get("/fan-check")
async def fan_check(current_fan: User = Depends(get_current_fan)) -> dict[str, str]:
    """Protected fan-only verification route."""
    return {"status": "ok", "role": current_fan.role.value}


@router.get("/admin-check")
async def admin_check(current_admin: User = Depends(get_current_admin)) -> dict[str, str]:
    """Protected admin-only verification route."""
    return {"status": "ok", "role": current_admin.role.value}

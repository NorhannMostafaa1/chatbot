from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import jwt, JWTError

from app.api.dependencies import SessionDep, TenantScopedUser
from app.core import security
from app.core.config import settings
from app.models.user import User
from app.schemas.token import RefreshRequest, Token, TokenPayload
from app.schemas.user import User as UserSchema

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _issue_token_pair(user_id) -> Token:
    access_token = security.create_access_token(
        subject=user_id, expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    refresh_token = security.create_refresh_token(
        subject=user_id, expires_delta=timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES)
    )
    return Token(access_token=access_token, refresh_token=refresh_token)


@router.post("/login", response_model=Token)
def login_access_token(db: SessionDep, form_data: OAuth2PasswordRequestForm = Depends()) -> Token:  # noqa: B008
    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not user.password_hash or not security.verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    if user.status != "active":
        raise HTTPException(status_code=400, detail="Inactive user")

    return _issue_token_pair(user.id)


@router.post("/refresh", response_model=Token)
def refresh_access_token(db: SessionDep, body: RefreshRequest) -> Token:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate refresh token",
    )
    try:
        payload = jwt.decode(body.refresh_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        token_data = TokenPayload(**payload)
    except JWTError:
        raise credentials_exception

    if token_data.type != "refresh" or token_data.sub is None:
        raise credentials_exception

    user = db.query(User).filter(User.id == token_data.sub).first()
    if user is None or user.status != "active":
        raise credentials_exception

    return _issue_token_pair(user.id)


@router.get("/me", response_model=UserSchema)
async def read_users_me(current_user: TenantScopedUser) -> UserSchema:
    return current_user

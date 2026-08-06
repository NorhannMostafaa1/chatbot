from typing import Generator, Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenant_context import set_current_tenant_id
from app.database import SessionLocal
from app.models.user import User
from app.schemas.token import TokenPayload

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


SessionDep = Annotated[Session, Depends(get_db)]
TokenDep = Annotated[str, Depends(oauth2_scheme)]


# NOTE ON async def BELOW:
# These dependencies (and the route handlers that use TenantScopedUser /
# TenantAdminUser) must be `async def`, not plain `def`. FastAPI runs each
# *sync* dependency and the endpoint itself in separate threadpool calls,
# each with its own independently-copied contextvars snapshot — a
# set_current_tenant_id() inside a sync dependency never becomes visible
# to a sync route handler, because they don't share a context. Making the
# whole chain async keeps everything on the same asyncio task, so the
# ContextVar mutation set here is actually visible downstream. The DB
# calls inside are still synchronous (blocking) SQLAlchemy calls; that's a
# deliberate simplification for this project's scope, not a concurrency
# best practice for a high-throughput production service.
async def get_current_user(db: SessionDep, token: TokenDep) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        token_data = TokenPayload(**payload)
        if token_data.sub is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.id == token_data.sub).first()
    if user is None:
        raise credentials_exception
    if user.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not active")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_current_tenant_user(current_user: CurrentUser) -> User:
    """
    Every tenant-scoped route should depend on this (via TenantScopedUser)
    instead of CurrentUser directly. It sets the request-scoped tenant
    context (app/core/tenant_context.py) so repositories/services can rely
    on `require_current_tenant_id()` / `apply_tenant_filter()` without
    every function needing tenant_id threaded through its signature.

    This is what turns "the user belongs to a tenant" into "this request
    is confined to that tenant" for every DB access made while handling it.
    """
    set_current_tenant_id(current_user.tenant_id)
    return current_user


TenantScopedUser = Annotated[User, Depends(get_current_tenant_user)]


async def require_tenant_admin(current_user: TenantScopedUser) -> User:
    if not current_user.is_tenant_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action requires tenant administrator privileges.",
        )
    return current_user


TenantAdminUser = Annotated[User, Depends(require_tenant_admin)]

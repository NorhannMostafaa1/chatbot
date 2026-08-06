"""
Request-scoped tenant context.

Every authenticated request belongs to exactly one tenant (the tenant of
the logged-in user). We store the active tenant_id in a ContextVar so that
repositories/services deep in the call stack can filter by tenant without
having to thread tenant_id through every function signature — while still
making it hard to *forget* to filter, via `require_current_tenant_id()`
and `apply_tenant_filter()`.

The ContextVar is set once per request by `TenantDep` in app/api/dependencies.py
and is automatically isolated between concurrent requests by asyncio/Starlette.

IMPORTANT: This is a convenience layer, not the sole line of defense.
Every tenant-scoped SQLAlchemy model also carries an explicit tenant_id
column and foreign key, and repositories should still filter by tenant_id
explicitly wherever practical. The point of both layers is that a single
missed `.filter(tenant_id=...)` should not be enough to leak data across
tenants.
"""
from contextvars import ContextVar
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Query

_current_tenant_id: ContextVar[Optional[UUID]] = ContextVar("current_tenant_id", default=None)


class TenantContextError(Exception):
    """Raised when tenant-scoped code runs without an active tenant context."""


def set_current_tenant_id(tenant_id: UUID) -> None:
    _current_tenant_id.set(tenant_id)


def clear_current_tenant_id() -> None:
    _current_tenant_id.set(None)


def get_current_tenant_id() -> Optional[UUID]:
    return _current_tenant_id.get()


def require_current_tenant_id() -> UUID:
    """Use this in services/repositories that must never run without a tenant scope."""
    tenant_id = _current_tenant_id.get()
    if tenant_id is None:
        raise TenantContextError(
            "No tenant context is set for this operation. This code path must "
            "run behind an authenticated, tenant-scoped request."
        )
    return tenant_id


def apply_tenant_filter(query: Query, model) -> Query:
    """
    Apply the current tenant's filter to a SQLAlchemy query for any model
    that has a tenant_id column. Use this in repositories as the default
    way to scope reads/writes, e.g.:

        query = apply_tenant_filter(db.query(DatabaseConnection), DatabaseConnection)
    """
    tenant_id = require_current_tenant_id()
    return query.filter(model.tenant_id == tenant_id)

import uuid

import pytest

from app.core.tenant_context import (
    TenantContextError,
    clear_current_tenant_id,
    get_current_tenant_id,
    require_current_tenant_id,
    set_current_tenant_id,
)


def test_unset_context_raises_on_require():
    clear_current_tenant_id()
    assert get_current_tenant_id() is None
    with pytest.raises(TenantContextError):
        require_current_tenant_id()


def test_set_and_get_round_trip():
    tid = uuid.uuid4()
    set_current_tenant_id(tid)
    assert get_current_tenant_id() == tid
    assert require_current_tenant_id() == tid
    clear_current_tenant_id()


def test_apply_tenant_filter_scopes_query(db, tenant):
    from app.core.tenant_context import apply_tenant_filter
    from app.models import Tenant, User

    other_tenant = Tenant(id=uuid.uuid4(), name="Other", code=f"other-{uuid.uuid4().hex[:8]}")
    db.add(other_tenant)
    db.flush()

    u1 = User(id=uuid.uuid4(), tenant_id=tenant.id, email="a@acme.com")
    u2 = User(id=uuid.uuid4(), tenant_id=other_tenant.id, email="b@other.com")
    db.add_all([u1, u2])
    db.flush()

    set_current_tenant_id(tenant.id)
    results = apply_tenant_filter(db.query(User), User).all()
    clear_current_tenant_id()

    assert u1 in results
    assert u2 not in results

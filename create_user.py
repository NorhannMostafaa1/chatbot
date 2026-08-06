import uuid

from app.database import SessionLocal
from app.models.tenant import Tenant
from app.models.user import User
from app.core.security import get_password_hash

db = SessionLocal()

try:
    tenant = Tenant(
        id=uuid.uuid4(),
        name="Test Tenant",
        code="test-tenant",
        status="active",
    )

    db.add(tenant)
    db.flush()

    user = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        email="admin@test.com",
        full_name="Test Admin",
        password_hash=get_password_hash("Test1234!"),
        status="active",
        is_tenant_admin=True,
    )

    db.add(user)
    db.commit()

    print("User created successfully!")
    print("Email: admin@test.com")
    print("Password: Test1234!")

except Exception as e:
    db.rollback()
    print("ERROR:", e)

finally:
    db.close()
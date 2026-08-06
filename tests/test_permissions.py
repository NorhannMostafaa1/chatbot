import uuid

from app.core.permissions import build_allowed_schema, resolve_table_access
from app.models import (
    ColumnPermission,
    DatabaseColumn,
    DatabaseConnection,
    DatabaseTable,
    Role,
    TablePermission,
    User,
    UserRole,
)


def _make_connection(db, tenant):
    conn = DatabaseConnection(id=uuid.uuid4(), tenant_id=tenant.id, name="prod", database_type="postgresql")
    db.add(conn)
    db.flush()
    return conn


def _make_customers_table(db, tenant, conn):
    table = DatabaseTable(id=uuid.uuid4(), tenant_id=tenant.id, connection_id=conn.id, table_name="customers")
    db.add(table)
    db.flush()
    cols = {
        "id": DatabaseColumn(id=uuid.uuid4(), tenant_id=tenant.id, table_id=table.id, column_name="id", data_type="uuid"),
        "name": DatabaseColumn(id=uuid.uuid4(), tenant_id=tenant.id, table_id=table.id, column_name="name", data_type="varchar"),
        "ssn": DatabaseColumn(id=uuid.uuid4(), tenant_id=tenant.id, table_id=table.id, column_name="ssn", data_type="varchar", is_sensitive=True),
    }
    db.add_all(cols.values())
    db.flush()
    return table, cols


def test_no_grant_is_default_deny(db, tenant):
    conn = _make_connection(db, tenant)
    table, _ = _make_customers_table(db, tenant, conn)
    user = User(id=uuid.uuid4(), tenant_id=tenant.id, email="noaccess@acme.com")
    db.add(user)
    db.flush()

    access = resolve_table_access(db, user, conn.id, table)

    assert access.can_read is False
    assert access.readable_columns == []


def test_role_grants_union_and_reallow_column(db, tenant):
    conn = _make_connection(db, tenant)
    table, cols = _make_customers_table(db, tenant, conn)

    user = User(id=uuid.uuid4(), tenant_id=tenant.id, email="analyst@acme.com")
    role_support = Role(id=uuid.uuid4(), tenant_id=tenant.id, name="support")
    role_finance = Role(id=uuid.uuid4(), tenant_id=tenant.id, name="finance")
    db.add_all([user, role_support, role_finance])
    db.flush()
    db.add_all([UserRole(user_id=user.id, role_id=role_support.id), UserRole(user_id=user.id, role_id=role_finance.id)])

    support_grant = TablePermission(
        id=uuid.uuid4(), tenant_id=tenant.id, role_id=role_support.id,
        connection_id=conn.id, table_id=table.id, can_read=True, row_filter={"country": "EG"},
    )
    finance_grant = TablePermission(
        id=uuid.uuid4(), tenant_id=tenant.id, role_id=role_finance.id,
        connection_id=conn.id, table_id=table.id, can_read=True, row_filter={"country": "SA"},
    )
    db.add_all([support_grant, finance_grant])
    db.flush()
    # support explicitly denies ssn; finance says nothing about ssn (implicit allow) -> union re-allows it
    db.add(ColumnPermission(id=uuid.uuid4(), table_permission_id=support_grant.id, column_id=cols["ssn"].id, can_read=False))
    db.flush()

    access = resolve_table_access(db, user, conn.id, table)

    assert access.can_read is True
    assert set(access.readable_columns) == {"id", "name", "ssn"}
    assert len(access.row_filters) == 2  # both roles' filters carried through for OR'ing downstream


def test_direct_user_grant_overrides_roles_and_its_own_restriction_applies(db, tenant):
    conn = _make_connection(db, tenant)
    table, cols = _make_customers_table(db, tenant, conn)

    user = User(id=uuid.uuid4(), tenant_id=tenant.id, email="direct@acme.com")
    role_finance = Role(id=uuid.uuid4(), tenant_id=tenant.id, name="finance")
    db.add_all([user, role_finance])
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=role_finance.id))

    # Role grant would allow everything including ssn...
    role_grant = TablePermission(
        id=uuid.uuid4(), tenant_id=tenant.id, role_id=role_finance.id,
        connection_id=conn.id, table_id=table.id, can_read=True,
    )
    # ...but a direct user-specific grant exists, which must take priority and be evaluated alone.
    direct_grant = TablePermission(
        id=uuid.uuid4(), tenant_id=tenant.id, user_id=user.id,
        connection_id=conn.id, table_id=table.id, can_read=True,
    )
    db.add_all([role_grant, direct_grant])
    db.flush()
    db.add(ColumnPermission(id=uuid.uuid4(), table_permission_id=direct_grant.id, column_id=cols["ssn"].id, can_read=False))
    db.flush()

    access = resolve_table_access(db, user, conn.id, table)

    assert access.can_read is True
    assert "ssn" not in access.readable_columns  # only grant in effect restricts it; role grant is ignored
    assert "name" in access.readable_columns


def test_allowed_schema_excludes_tables_without_a_grant(db, tenant):
    conn = _make_connection(db, tenant)
    customers, _ = _make_customers_table(db, tenant, conn)
    orders = DatabaseTable(id=uuid.uuid4(), tenant_id=tenant.id, connection_id=conn.id, table_name="orders")
    db.add(orders)
    db.flush()

    user = User(id=uuid.uuid4(), tenant_id=tenant.id, email="reader@acme.com")
    db.add(user)
    db.flush()
    db.add(TablePermission(
        id=uuid.uuid4(), tenant_id=tenant.id, user_id=user.id,
        connection_id=conn.id, table_id=customers.id, can_read=True,
    ))
    db.flush()

    schema = build_allowed_schema(db, user, conn.id)

    assert "customers" in schema
    assert "orders" not in schema  # no grant -> the LLM never even learns this table exists
    assert schema["customers"]["access"] == "read"

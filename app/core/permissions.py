"""
Permission resolution.

This is the layer that decides what a specific user is allowed to see and
do against a specific database_connection, at table, column, and row
granularity. It is deliberately kept separate from the LLM/agent code:
the agent never decides permissions, it only ever receives the
already-filtered result of `build_allowed_schema()` below and the SQL
validator re-checks against the same source of truth before execution.

Design rules (documented, since permission-merge semantics are not
self-evident):
  - A user-specific TablePermission (user_id set) overrides any
    role-based TablePermission for that same table, if one exists.
  - Otherwise, permissions are unioned across all of the user's roles:
    can_read/can_insert/can_update/can_delete are true if ANY of the
    user's roles grants it.
  - If multiple roles each contribute a row_filter for the same table,
    the filters are combined with OR (a row is visible if it satisfies
    any granted role's filter) — this matches the common RBAC expectation
    that adding a role only ever grants additional visibility, never
    silently narrows what a user could already see through another role.
  - A user with NO matching TablePermission for a table has NO access to
    it — access is default-deny.
  - Column-level access defaults to "readable" only if the table itself
    is readable AND no ColumnPermission row explicitly sets can_read=False
    for that column under the resolved TablePermission.
"""
from dataclasses import dataclass, field
from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database_schema import DatabaseTable, DatabaseColumn
from app.models.table_permission import TablePermission, ColumnPermission
from app.models.role import UserRole
from app.models.user import User


@dataclass
class ResolvedColumnAccess:
    column_name: str
    can_read: bool = True
    can_filter: bool = True
    can_aggregate: bool = True
    mask_type: Optional[str] = None


@dataclass
class ResolvedTableAccess:
    table_name: str
    can_read: bool = False
    can_insert: bool = False
    can_update: bool = False
    can_delete: bool = False
    row_filters: list[dict] = field(default_factory=list)  # OR'd together
    columns: dict[str, ResolvedColumnAccess] = field(default_factory=dict)

    @property
    def access_label(self) -> str:
        return "read_write" if (self.can_insert or self.can_update or self.can_delete) else "read"

    @property
    def readable_columns(self) -> list[str]:
        return [c.column_name for c in self.columns.values() if c.can_read]


class PermissionError_(Exception):
    """Raised when an operation is attempted without the required permission."""


def _user_role_ids(db: Session, user_id: UUID) -> list[UUID]:
    return [r.role_id for r in db.query(UserRole).filter(UserRole.user_id == user_id).all()]


def _resolve_table_permissions(
    db: Session, user: User, connection_id: UUID, table_id: UUID
) -> Optional[TablePermission]:
    """Return the user-specific TablePermission if one exists, else None (caller unions roles)."""
    return (
        db.query(TablePermission)
        .filter(
            TablePermission.tenant_id == user.tenant_id,
            TablePermission.connection_id == connection_id,
            TablePermission.table_id == table_id,
            TablePermission.user_id == user.id,
        )
        .first()
    )


def resolve_table_access(
    db: Session, user: User, connection_id: UUID, table: DatabaseTable
) -> ResolvedTableAccess:
    """
    Resolve the effective access a user has to a single table on a given
    connection, merging user-specific and role-based grants per the rules
    documented at the top of this module.
    """
    result = ResolvedTableAccess(table_name=table.table_name)

    user_grant = _resolve_table_permissions(db, user, connection_id, table.id)
    grants: list[TablePermission] = []

    if user_grant is not None:
        grants = [user_grant]
    else:
        role_ids = _user_role_ids(db, user.id)
        if role_ids:
            grants = (
                db.query(TablePermission)
                .filter(
                    TablePermission.tenant_id == user.tenant_id,
                    TablePermission.connection_id == connection_id,
                    TablePermission.table_id == table.id,
                    TablePermission.role_id.in_(role_ids),
                )
                .all()
            )

    if not grants:
        return result  # default-deny: can_read stays False, no columns

    for grant in grants:
        result.can_read = result.can_read or grant.can_read
        result.can_insert = result.can_insert or grant.can_insert
        result.can_update = result.can_update or grant.can_update
        result.can_delete = result.can_delete or grant.can_delete
        if grant.row_filter:
            result.row_filters.append(grant.row_filter)

    if not result.can_read:
        return result

    # Column resolution. A column is readable if AT LEAST ONE of the
    # resolved grants permits it, where "permits" means either:
    #   (a) the grant has no ColumnPermission row for this column at all
    #       (a table-level grant implicitly permits all its columns unless
    #       explicitly restricted), or
    #   (b) the grant's ColumnPermission row has can_read=True.
    # This keeps column access consistent with the table-level union rule:
    # granting an additional role can only add visibility, never silently
    # remove it via another role's stricter column rule.
    columns = db.query(DatabaseColumn).filter(DatabaseColumn.table_id == table.id).all()

    grant_ids = [g.id for g in grants]
    col_perms_by_grant: dict[UUID, dict[UUID, ColumnPermission]] = {}
    if grant_ids:
        for cp in db.query(ColumnPermission).filter(ColumnPermission.table_permission_id.in_(grant_ids)).all():
            col_perms_by_grant.setdefault(cp.table_permission_id, {})[cp.column_id] = cp

    for col in columns:
        can_read = can_filter = can_aggregate = False
        mask_type: Optional[str] = None
        for grant in grants:
            cp = col_perms_by_grant.get(grant.id, {}).get(col.id)
            if cp is None:
                # No explicit restriction under this grant -> full default access via it.
                can_read = can_filter = can_aggregate = True
                continue
            can_read = can_read or cp.can_read
            can_filter = can_filter or cp.can_filter
            can_aggregate = can_aggregate or cp.can_aggregate
            if cp.mask_type and not mask_type:
                mask_type = cp.mask_type
        result.columns[col.column_name] = ResolvedColumnAccess(
            column_name=col.column_name,
            can_read=can_read,
            can_filter=can_filter,
            can_aggregate=can_aggregate,
            mask_type=mask_type,
        )

    return result


def build_allowed_schema(
    db: Session, user: User, connection_id: UUID, table_names: Optional[list[str]] = None
) -> dict:
    """
    Build the permission-filtered schema dict handed to the SQL generation
    agent, matching the shape from the assignment (section 6):

        {
          "customers": {"access": "read", "columns": ["id", "name", "country"]},
          "orders": {"access": "read_write", "columns": [...]},
        }

    Tables the user cannot read, and columns the user cannot read, are
    simply absent — the agent never learns they exist. This is the ONLY
    schema representation that should ever be passed into an LLM prompt.
    """
    query = db.query(DatabaseTable).filter(
        DatabaseTable.tenant_id == user.tenant_id,
        DatabaseTable.connection_id == connection_id,
        DatabaseTable.is_enabled.is_(True),
    )
    if table_names:
        query = query.filter(DatabaseTable.table_name.in_(table_names))

    allowed_schema: dict = {}
    for table in query.all():
        access = resolve_table_access(db, user, connection_id, table)
        if not access.can_read or not access.readable_columns:
            continue
        allowed_schema[table.table_name] = {
            "access": access.access_label,
            "columns": access.readable_columns,
            "row_filters": access.row_filters,  # consumed by the SQL validator/executor, not the LLM prompt
        }
    return allowed_schema


def assert_table_readable(db: Session, user: User, connection_id: UUID, table: DatabaseTable) -> ResolvedTableAccess:
    access = resolve_table_access(db, user, connection_id, table)
    if not access.can_read:
        raise PermissionError_(f"User does not have read access to table '{table.table_name}'.")
    return access

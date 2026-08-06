import time
import uuid

import pytest

from app.core.encryption import encrypt_value
from app.exceptions import UnsafeSQLError
from app.models.database_connection import DatabaseConnection
from app.services.database.query_executor import QueryExecutionError, execute_query
from app.services.database.query_validator import validate_sql


@pytest.fixture()
def real_connection(tenant):
    """A DatabaseConnection row (not persisted — no db.add needed) pointed
    at the real, seeded fake_customer_db, for exercising the executor
    directly without going through the HTTP layer."""
    return DatabaseConnection(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        name="fake-customer-db",
        database_type="postgresql",
        host="localhost",
        port=5432,
        database_name="fake_customer_db",
        username="postgres",
        encrypted_password=encrypt_value("postgres"),
    )


ALLOWED_SCHEMA = {
    "customers": {"access": "read", "columns": ["id", "name", "country"], "row_filters": []},
    "orders": {"access": "read", "columns": ["id", "customer_id", "amount", "status"], "row_filters": []},
}


def test_execute_returns_real_rows(real_connection):
    validated = validate_sql("SELECT id, name, country FROM customers ORDER BY id", "postgresql", ALLOWED_SCHEMA)
    result = execute_query(real_connection, "postgres", validated.sql)

    assert result.row_count == 4
    assert set(result.columns) == {"id", "name", "country"}
    assert result.rows[0]["name"] == "Alice"
    assert result.execution_time_ms >= 0


def test_execute_respects_injected_row_limit(real_connection):
    validated = validate_sql("SELECT id FROM customers LIMIT 2", "postgresql", ALLOWED_SCHEMA)
    result = execute_query(real_connection, "postgres", validated.sql)
    assert result.row_count == 2


def test_row_filter_actually_restricts_real_returned_data(real_connection):
    """The single most important test in this suite: proves that a
    row_filter from table_permissions isn't just a string injected into
    the SQL text, but genuinely changes which real rows come back from a
    live database."""
    schema_with_filter = {
        "customers": {
            "access": "read",
            "columns": ["id", "name", "country"],
            "row_filters": [{"country": "EG"}],
        }
    }
    validated = validate_sql("SELECT id, name, country FROM customers", "postgresql", schema_with_filter)
    result = execute_query(real_connection, "postgres", validated.sql)

    assert result.row_count == 2  # Alice and Dave are the only 'EG' rows in the seeded data
    assert all(row["country"] == "EG" for row in result.rows)
    names = {row["name"] for row in result.rows}
    assert names == {"Alice", "Dave"}


def test_multi_grant_row_filter_ors_correctly_against_real_data(real_connection):
    schema_with_filter = {
        "customers": {
            "access": "read",
            "columns": ["id", "name", "country"],
            "row_filters": [{"country": "EG"}, {"country": "US"}],
        }
    }
    validated = validate_sql("SELECT name, country FROM customers", "postgresql", schema_with_filter)
    result = execute_query(real_connection, "postgres", validated.sql)

    names = {row["name"] for row in result.rows}
    assert names == {"Alice", "Dave", "Carol"}  # EG (Alice, Dave) OR US (Carol) — Bob (SA) excluded


def test_no_filter_returns_all_rows_for_comparison(real_connection):
    validated = validate_sql("SELECT name FROM customers", "postgresql", ALLOWED_SCHEMA)
    result = execute_query(real_connection, "postgres", validated.sql)
    assert result.row_count == 4  # confirms the filtered tests above are actually restricting, not coincidence


def test_column_not_in_allowed_schema_never_reaches_execution(real_connection):
    # ssn exists in the real table but is not in ALLOWED_SCHEMA — must be
    # rejected at validation, well before any connection to the database.
    with pytest.raises(UnsafeSQLError):
        validate_sql("SELECT ssn FROM customers", "postgresql", ALLOWED_SCHEMA)


def test_join_query_executes_correctly(real_connection):
    validated = validate_sql(
        "SELECT c.name, o.amount FROM customers c JOIN orders o ON o.customer_id = c.id WHERE o.status = 'paid'",
        "postgresql",
        ALLOWED_SCHEMA,
    )
    result = execute_query(real_connection, "postgres", validated.sql)
    assert result.row_count == 3  # Alice, Carol, Dave have 'paid' orders; Bob's is 'pending'


def test_result_size_cap_truncates_large_results(real_connection, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "SQL_MAX_RESULT_SIZE_KB", 0)  # force truncation immediately
    validated = validate_sql("SELECT * FROM customers", "postgresql", ALLOWED_SCHEMA)
    result = execute_query(real_connection, "postgres", validated.sql)
    assert result.truncated is True
    assert result.row_count == 0


def test_bad_credentials_raise_clean_error_not_leak_password(real_connection):
    real_connection.encrypted_password = encrypt_value("wrong-password")
    validated = validate_sql("SELECT id FROM customers", "postgresql", ALLOWED_SCHEMA)
    with pytest.raises(QueryExecutionError) as exc_info:
        execute_query(real_connection, "wrong-password", validated.sql)
    assert "wrong-password" not in str(exc_info.value)


def test_statement_timeout_actually_aborts_a_slow_query(real_connection, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "SQL_QUERY_TIMEOUT_SECONDS", 1)
    # pg_sleep isn't in ALLOWED_SCHEMA's tables, but it's a function call,
    # not a table reference, so it passes validation as-is (no FROM clause
    # to check against the allowlist) — used here purely to prove the
    # timeout is real, not to bypass anything.
    validated = validate_sql("SELECT pg_sleep(5)", "postgresql", ALLOWED_SCHEMA)

    start = time.monotonic()
    with pytest.raises(QueryExecutionError):
        execute_query(real_connection, "postgres", validated.sql)
    elapsed = time.monotonic() - start
    assert elapsed < 4  # aborted well before the full 5s sleep completed

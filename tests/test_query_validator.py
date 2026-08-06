import pytest

from app.exceptions import UnsafeSQLError
from app.services.database.query_validator import validate_sql

ALLOWED_SCHEMA = {
    "customers": {"access": "read", "columns": ["id", "name", "country"], "row_filters": []},
    "orders": {"access": "read", "columns": ["id", "customer_id", "amount"], "row_filters": []},
}


def test_simple_select_passes():
    result = validate_sql("SELECT id, name FROM customers", "postgresql", ALLOWED_SCHEMA)
    assert "customers" in result.referenced_tables
    assert "SELECT" in result.sql.upper()


def test_select_star_passes():
    result = validate_sql("SELECT * FROM customers", "postgresql", ALLOWED_SCHEMA)
    assert result.referenced_tables == ["customers"]


def test_with_cte_passes():
    result = validate_sql(
        "WITH recent AS (SELECT id, name FROM customers) SELECT * FROM recent", "postgresql", ALLOWED_SCHEMA
    )
    assert result.referenced_tables == ["customers"]


def test_union_passes():
    result = validate_sql(
        "SELECT id FROM customers UNION SELECT id FROM orders", "postgresql", ALLOWED_SCHEMA
    )
    assert set(result.referenced_tables) == {"customers", "orders"}


def test_explain_is_stripped_validated_and_reattached():
    result = validate_sql("EXPLAIN SELECT id FROM customers", "postgresql", ALLOWED_SCHEMA)
    assert result.was_explain is True
    assert result.sql.upper().startswith("EXPLAIN")
    assert "customers" in result.referenced_tables


@pytest.mark.parametrize("sql", [
    "DROP TABLE customers",
    "TRUNCATE customers",
    "ALTER TABLE customers ADD COLUMN x INT",
    "CREATE TABLE evil (id INT)",
    "GRANT SELECT ON customers TO someone",
    "REVOKE SELECT ON customers FROM someone",
    "INSERT INTO customers (id) VALUES (1)",
    "UPDATE customers SET name = 'x'",
    "DELETE FROM customers",
])
def test_destructive_or_write_statements_are_blocked(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql, "postgresql", ALLOWED_SCHEMA)


def test_multiple_statements_are_blocked():
    with pytest.raises(UnsafeSQLError, match="single SQL statement"):
        validate_sql("SELECT * FROM customers; DROP TABLE customers;", "postgresql", ALLOWED_SCHEMA)


def test_stacked_query_via_semicolon_after_select_is_blocked():
    with pytest.raises(UnsafeSQLError):
        validate_sql("SELECT 1; SELECT 2;", "postgresql", ALLOWED_SCHEMA)


def test_comment_based_smuggling_does_not_reach_execution():
    # Whatever happens, DROP must never become a live, executable
    # statement. Two safe outcomes are both acceptable here: either the
    # trailing text is neutralized into a harmless comment and the query
    # proceeds, or the defense-in-depth keyword scan sees "DROP" even
    # inside that comment and rejects the whole query outright (which is
    # what actually happens — a stricter, equally safe outcome).
    try:
        result = validate_sql("SELECT * FROM customers -- ; DROP TABLE customers", "postgresql", ALLOWED_SCHEMA)
    except UnsafeSQLError as exc:
        assert "DROP" in str(exc)
        return
    assert "DROP TABLE" not in result.sql.upper()
    assert result.referenced_tables == ["customers"]


def test_table_not_in_allowed_schema_is_blocked():
    with pytest.raises(UnsafeSQLError, match="not in the permitted schema"):
        validate_sql("SELECT * FROM employees", "postgresql", ALLOWED_SCHEMA)


def test_column_not_in_allowed_schema_is_blocked():
    with pytest.raises(UnsafeSQLError, match="not permitted"):
        validate_sql("SELECT ssn FROM customers", "postgresql", ALLOWED_SCHEMA)


def test_qualified_column_not_permitted_is_blocked():
    with pytest.raises(UnsafeSQLError, match="not permitted"):
        validate_sql("SELECT c.ssn FROM customers c", "postgresql", ALLOWED_SCHEMA)


def test_table_hidden_inside_subquery_is_blocked():
    with pytest.raises(UnsafeSQLError, match="not in the permitted schema"):
        validate_sql(
            "SELECT * FROM customers WHERE id IN (SELECT customer_id FROM secret_orders)",
            "postgresql",
            ALLOWED_SCHEMA,
        )


def test_table_hidden_inside_cte_is_blocked():
    with pytest.raises(UnsafeSQLError, match="not in the permitted schema"):
        validate_sql(
            "WITH x AS (SELECT * FROM secret_table) SELECT * FROM x", "postgresql", ALLOWED_SCHEMA
        )


@pytest.mark.parametrize("schema_prefix", ["pg_catalog", "information_schema", "pg_toast"])
def test_blocked_system_schemas_are_rejected(schema_prefix):
    with pytest.raises(UnsafeSQLError, match="not allowed"):
        validate_sql(f"SELECT * FROM {schema_prefix}.some_table", "postgresql", ALLOWED_SCHEMA)


def test_row_limit_is_injected_when_absent():
    result = validate_sql("SELECT * FROM customers", "postgresql", ALLOWED_SCHEMA)
    assert "LIMIT" in result.sql.upper()


def test_row_limit_is_clamped_when_excessive():
    from app.core.config import settings

    result = validate_sql(
        f"SELECT * FROM customers LIMIT {settings.SQL_MAX_ROW_LIMIT * 10}", "postgresql", ALLOWED_SCHEMA
    )
    assert f"LIMIT {settings.SQL_MAX_ROW_LIMIT}" in result.sql.upper()
    assert f"LIMIT {settings.SQL_MAX_ROW_LIMIT * 10}" not in result.sql.upper()


def test_row_limit_smaller_than_max_is_left_alone():
    result = validate_sql("SELECT * FROM customers LIMIT 5", "postgresql", ALLOWED_SCHEMA)
    assert "LIMIT 5" in result.sql.upper()


def test_row_filter_is_injected_into_where_clause():
    schema = {
        "customers": {
            "access": "read",
            "columns": ["id", "name", "country"],
            "row_filters": [{"country": "EG"}],
        }
    }
    result = validate_sql("SELECT id, name FROM customers", "postgresql", schema)
    assert "COUNTRY" in result.sql.upper()
    assert "EG" in result.sql


def test_row_filter_with_alias_uses_alias_qualifier():
    schema = {
        "customers": {
            "access": "read",
            "columns": ["id", "name", "country"],
            "row_filters": [{"country": "EG"}],
        }
    }
    result = validate_sql("SELECT c.id FROM customers c", "postgresql", schema)
    assert "C.COUNTRY" in result.sql.upper() or '"c"."country"' in result.sql.lower()


def test_multiple_row_filter_grants_are_ord():
    schema = {
        "customers": {
            "access": "read",
            "columns": ["id", "country"],
            "row_filters": [{"country": "EG"}, {"country": "SA"}],
        }
    }
    result = validate_sql("SELECT id FROM customers", "postgresql", schema)
    assert "EG" in result.sql and "SA" in result.sql
    assert " OR " in result.sql.upper()


def test_row_filtered_table_only_in_subquery_is_rejected():
    schema = {
        "customers": {"access": "read", "columns": ["id", "country"], "row_filters": []},
        "orders": {
            "access": "read",
            "columns": ["id", "customer_id"],
            "row_filters": [{"customer_id": 1}],
        },
    }
    with pytest.raises(UnsafeSQLError, match="subquery or CTE"):
        validate_sql(
            "SELECT * FROM customers WHERE id IN (SELECT customer_id FROM orders)", "postgresql", schema
        )


def test_unparseable_sql_is_rejected():
    with pytest.raises(UnsafeSQLError):
        validate_sql("SELECT FROM WHERE ??? garbage", "postgresql", ALLOWED_SCHEMA)


def test_empty_sql_is_rejected():
    with pytest.raises(UnsafeSQLError):
        validate_sql("   ", "postgresql", ALLOWED_SCHEMA)


def test_no_tables_referenced_is_fine():
    # a pure computed value query, no table access at all
    result = validate_sql("SELECT 1 AS total", "postgresql", ALLOWED_SCHEMA)
    assert result.referenced_tables == []

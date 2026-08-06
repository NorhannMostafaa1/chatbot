"""Shared constants — kept in one place so the SQL validator, the agent
classifier, and the docs/tests all reference the same source of truth."""


class ChatIntent:
    GENERAL = "general"
    DATABASE = "database"
    DOCUMENT = "document"
    HYBRID = "hybrid"
    CLARIFICATION = "clarification"

    ALL = (GENERAL, DATABASE, DOCUMENT, HYBRID, CLARIFICATION)


# Section 10 of the assignment spec — SQL security controls.
SQL_ALLOWED_STATEMENT_TYPES = {"SELECT", "WITH", "EXPLAIN"}

SQL_BLOCKED_KEYWORDS = {
    "DROP",
    "TRUNCATE",
    "ALTER",
    "CREATE",
    "GRANT",
    "REVOKE",
    "EXEC",
    "EXECUTE",
    "CALL",
    "COPY",
    "ATTACH",
    "DETACH",
    "INSERT",
    "UPDATE",
    "DELETE",
    "MERGE",
    "VACUUM",
}

# Postgres/MySQL/MSSQL/Oracle system schemas the validator must never allow
# a generated query to reference, regardless of stated table permissions.
SQL_BLOCKED_SCHEMAS = {
    "pg_catalog",
    "information_schema",
    "sys",
    "mysql",
    "performance_schema",
    "sysadmin",
}

SUPPORTED_DATABASE_TYPES = {"postgresql", "mysql", "sqlserver", "oracle"}

FILE_PROCESSING_STATUSES = {"pending", "processing", "completed", "failed"}
CONNECTION_STATUSES = {"pending", "active", "failed", "disabled"}

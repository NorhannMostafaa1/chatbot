"""
Executes SQL that has already been through query_validator.validate_sql().
This module trusts its input completely — it does not re-validate the
SQL text — so it must never be called with anything other than a
ValidatedQuery.sql string. The row-count limit is enforced upstream (the
validator injects/clamps LIMIT); this module adds two more safety nets:
a query timeout and a result-payload size cap, since a LIMIT clause alone
doesn't bound how expensive a query is to compute or how large individual
rows/columns might be.
"""
import datetime
import decimal
import time
import uuid as uuid_module
from dataclasses import dataclass, field

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.exceptions import AppError
from app.services.database.dialect_resolver import get_adapter


class QueryExecutionError(AppError):
    status_code = 400
    error_code = "query_execution_failed"


@dataclass
class ExecutionResult:
    columns: list[str] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    row_count: int = 0
    execution_time_ms: int = 0
    truncated: bool = False


def execute_query(connection, plaintext_password: str | None, validated_sql: str) -> ExecutionResult:
    adapter = get_adapter(connection.database_type)
    url = adapter.build_url(connection, plaintext_password)

    engine = None
    start = time.monotonic()
    try:
        engine = create_engine(url, connect_args=adapter.default_connect_args())
        with engine.connect() as conn:
            _apply_statement_timeout(conn, connection.database_type, settings.SQL_QUERY_TIMEOUT_SECONDS)
            result = conn.execute(text(validated_sql))
            columns = list(result.keys())

            rows: list[dict] = []
            total_bytes = 0
            truncated = False
            max_bytes = settings.SQL_MAX_RESULT_SIZE_KB * 1024

            for raw_row in result:
                row_dict = _serialize_row(dict(zip(columns, raw_row)))
                row_bytes = len(str(row_dict).encode("utf-8"))
                if total_bytes + row_bytes > max_bytes:
                    truncated = True
                    break
                rows.append(row_dict)
                total_bytes += row_bytes

        execution_time_ms = int((time.monotonic() - start) * 1000)
        return ExecutionResult(
            columns=columns, rows=rows, row_count=len(rows),
            execution_time_ms=execution_time_ms, truncated=truncated,
        )
    except SQLAlchemyError as exc:
        raise QueryExecutionError(f"Query execution failed: {exc}") from exc
    finally:
        if engine is not None:
            engine.dispose()


def _apply_statement_timeout(conn, database_type: str, timeout_seconds: int) -> None:
    """Best-effort per-query timeout. Not fatal if it can't be set (older
    server versions, insufficient privileges) — we'd rather run the query
    without the extra safety net than block every query outright."""
    try:
        if database_type == "postgresql":
            conn.execute(text(f"SET LOCAL statement_timeout = {timeout_seconds * 1000}"))
        elif database_type == "mysql":
            conn.execute(text(f"SET SESSION MAX_EXECUTION_TIME = {timeout_seconds * 1000}"))
        # SQL Server / Oracle don't have a simple universal per-statement
        # timeout settable this way; relying on the connection-level
        # timeout from the adapter's connect_args for those.
    except SQLAlchemyError:
        pass


def _serialize_row(row: dict) -> dict:
    def convert(value):
        if isinstance(value, decimal.Decimal):
            return float(value)
        if isinstance(value, (datetime.date, datetime.datetime)):
            return value.isoformat()
        if isinstance(value, uuid_module.UUID):
            return str(value)
        return value

    return {k: convert(v) for k, v in row.items()}

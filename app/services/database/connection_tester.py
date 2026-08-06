"""
Live connectivity test for a database_connection. Used both at creation
time and via the explicit POST /test endpoint.

Never returns the plaintext password or connection string, and scrubs it
out of any driver error message before it leaves this function — some
drivers include the DSN (with credentials) in their exception text.
"""
import time

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.services.database.adapters.base import ConnectionTestResult
from app.services.database.dialect_resolver import get_adapter


def _scrub(message: str, secret: str | None) -> str:
    if secret:
        message = message.replace(secret, "***")
    return message


def test_connection(connection, plaintext_password: str | None) -> ConnectionTestResult:
    adapter = get_adapter(connection.database_type)
    url = adapter.build_url(connection, plaintext_password)

    start = time.monotonic()
    engine = None
    try:
        engine = create_engine(
            url,
            connect_args=adapter.default_connect_args(),
            pool_pre_ping=False,
        )
        with engine.connect() as conn:
            conn.execute(text(adapter.test_query()))
        latency_ms = int((time.monotonic() - start) * 1000)
        return ConnectionTestResult(success=True, message="Connection successful.", latency_ms=latency_ms)
    except SQLAlchemyError as exc:
        return ConnectionTestResult(success=False, message=_scrub(str(exc), plaintext_password))
    except Exception as exc:  # driver-level errors that aren't SQLAlchemyError subclasses
        return ConnectionTestResult(success=False, message=_scrub(str(exc), plaintext_password))
    finally:
        if engine is not None:
            engine.dispose()

"""
Base interface every database adapter implements.

The point of this layer: connection_service.py, connection_tester.py, and
(later) the query executor should never contain an `if database_type ==
"postgresql"` branch. They call `get_adapter(connection.database_type)` and
work against this interface. Adding a fifth supported database type means
adding one new adapter file and registering it in dialect_resolver.py — no
other code changes, which is exactly the "runtime connections without
source-code changes" requirement from the assignment (that requirement is
about *tenants* adding connections at runtime without app changes; keeping
adapters swappable is what makes *engineers* able to add a new database
type without touching unrelated code).
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote_plus


@dataclass
class ConnectionTestResult:
    success: bool
    message: str
    latency_ms: Optional[int] = None


class DatabaseAdapter(ABC):
    #: SQLAlchemy dialect+driver prefix, e.g. "postgresql+psycopg2"
    dialect: str
    #: Standard port used when the connection doesn't specify one
    default_port: int

    def default_connect_args(self) -> dict:
        """Driver-level connect args (e.g. a short connect timeout)."""
        return {}

    def build_url(self, connection, password: Optional[str]) -> str:
        """
        Build a SQLAlchemy connection URL from a DatabaseConnection row and
        its decrypted password. Never called with the encrypted value —
        callers must decrypt first (see connection_tester.py).
        """
        user = quote_plus(connection.username) if connection.username else ""
        pwd = quote_plus(password) if password else ""
        auth = f"{user}:{pwd}@" if user or pwd else ""
        host = connection.host or "localhost"
        port = connection.port or self.default_port
        db_name = connection.database_name or ""
        return f"{self.dialect}://{auth}{host}:{port}/{db_name}"

    @abstractmethod
    def test_query(self) -> str:
        """A trivial, side-effect-free query used purely to confirm connectivity."""
        raise NotImplementedError

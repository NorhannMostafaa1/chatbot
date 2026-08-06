from typing import Optional
from urllib.parse import quote_plus

from app.services.database.adapters.base import DatabaseAdapter


class OracleAdapter(DatabaseAdapter):
    dialect = "oracle+oracledb"
    default_port = 1521

    def build_url(self, connection, password: Optional[str]) -> str:
        user = quote_plus(connection.username) if connection.username else ""
        pwd = quote_plus(password) if password else ""
        auth = f"{user}:{pwd}@" if user or pwd else ""
        host = connection.host or "localhost"
        port = connection.port or self.default_port
        # database_name holds the Oracle service name (not SID) by convention here.
        service_name = quote_plus(connection.database_name or "")
        return f"{self.dialect}://{auth}{host}:{port}/?service_name={service_name}"

    def test_query(self) -> str:
        return "SELECT 1 FROM dual"

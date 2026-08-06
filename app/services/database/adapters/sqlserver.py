from typing import Optional
from urllib.parse import quote_plus

from app.services.database.adapters.base import DatabaseAdapter


class SQLServerAdapter(DatabaseAdapter):
    dialect = "mssql+pyodbc"
    default_port = 1433

    def build_url(self, connection, password: Optional[str]) -> str:
        user = quote_plus(connection.username) if connection.username else ""
        pwd = quote_plus(password) if password else ""
        auth = f"{user}:{pwd}@" if user or pwd else ""
        host = connection.host or "localhost"
        port = connection.port or self.default_port
        db_name = connection.database_name or ""

        driver = (connection.connection_options or {}).get("odbc_driver", "ODBC Driver 18 for SQL Server")
        driver_param = quote_plus(driver)
        extra = "&TrustServerCertificate=yes" if not connection.ssl_enabled else ""
        return f"{self.dialect}://{auth}{host}:{port}/{db_name}?driver={driver_param}{extra}"

    def test_query(self) -> str:
        return "SELECT 1"

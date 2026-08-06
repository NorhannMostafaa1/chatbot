from app.exceptions import AppError
from app.services.database.adapters.base import DatabaseAdapter
from app.services.database.adapters.mysql import MySQLAdapter
from app.services.database.adapters.oracle import OracleAdapter
from app.services.database.adapters.postgresql import PostgreSQLAdapter
from app.services.database.adapters.sqlserver import SQLServerAdapter

_ADAPTERS: dict[str, DatabaseAdapter] = {
    "postgresql": PostgreSQLAdapter(),
    "mysql": MySQLAdapter(),
    "sqlserver": SQLServerAdapter(),
    "oracle": OracleAdapter(),
}


class UnsupportedDatabaseTypeError(AppError):
    status_code = 400
    error_code = "unsupported_database_type"


def get_adapter(database_type: str) -> DatabaseAdapter:
    adapter = _ADAPTERS.get(database_type)
    if adapter is None:
        raise UnsupportedDatabaseTypeError(
            f"'{database_type}' is not a supported database type. "
            f"Supported types: {', '.join(sorted(_ADAPTERS))}."
        )
    return adapter

from app.services.database.adapters.base import DatabaseAdapter


class PostgreSQLAdapter(DatabaseAdapter):
    dialect = "postgresql+psycopg2"
    default_port = 5432

    def default_connect_args(self) -> dict:
        return {"connect_timeout": 5}

    def test_query(self) -> str:
        return "SELECT 1"

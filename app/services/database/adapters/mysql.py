from app.services.database.adapters.base import DatabaseAdapter


class MySQLAdapter(DatabaseAdapter):
    dialect = "mysql+pymysql"
    default_port = 3306

    def default_connect_args(self) -> dict:
        return {"connect_timeout": 5}

    def test_query(self) -> str:
        return "SELECT 1"

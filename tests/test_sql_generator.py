import pytest

from app.services.llm.sql_generator import build_prompt, extract_sql

ALLOWED_SCHEMA = {
    "customers": {"access": "read", "columns": ["id", "name", "country"], "row_filters": []},
}


def test_build_prompt_includes_only_allowed_tables_and_columns():
    prompt = build_prompt("how many customers are there", ALLOWED_SCHEMA, "postgres")
    assert set(prompt.keys()) == {"system", "user"}
    assert "customers" in prompt["user"]
    assert '"id"' in prompt["user"] and '"name"' in prompt["user"] and '"country"' in prompt["user"]
    assert "how many customers are there" in prompt["user"]


def test_build_prompt_never_leaks_row_filters_to_the_model():
    schema = {
        "customers": {
            "access": "read",
            "columns": ["id", "country"],
            "row_filters": [{"country": "EG"}],
        }
    }
    prompt = build_prompt("count customers", schema, "postgres")
    # row_filters are enforced server-side by the validator, not something
    # the model should see or reason about — it shouldn't be in the prompt.
    assert "row_filters" not in prompt["user"]
    assert "EG" not in prompt["user"]


def test_system_prompt_states_the_dialect():
    prompt = build_prompt("q", ALLOWED_SCHEMA, "tsql")
    assert "tsql" in prompt["system"]


def test_system_prompt_forbids_destructive_statements():
    prompt = build_prompt("q", ALLOWED_SCHEMA, "postgres")
    assert "DROP" in prompt["system"] or "DELETE" in prompt["system"]


@pytest.mark.parametrize("raw,expected", [
    ("SELECT id FROM customers", "SELECT id FROM customers"),
    ("```sql\nSELECT id FROM customers\n```", "SELECT id FROM customers"),
    ("```\nSELECT id FROM customers\n```", "SELECT id FROM customers"),
    ("  SELECT id FROM customers  \n", "SELECT id FROM customers"),
])
def test_extract_sql_strips_fences_and_whitespace(raw, expected):
    assert extract_sql(raw) == expected


def test_extract_sql_returns_none_for_not_answerable():
    assert extract_sql("NOT_ANSWERABLE") is None
    assert extract_sql("  NOT_ANSWERABLE  ") is None


def test_generate_sql_raises_clear_error_without_api_key(monkeypatch):
    from app.core.config import settings
    from app.services.llm.sql_generator import SQLGenerationError, generate_sql

    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    with pytest.raises(SQLGenerationError, match="GEMINI_API_KEY"):
        generate_sql("how many customers", ALLOWED_SCHEMA, "postgres")

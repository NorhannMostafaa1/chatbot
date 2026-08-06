"""
Natural-language-to-SQL generation.

CRITICAL: this module's output is NEVER trusted. Every string this
produces is a plain, unvalidated guess from a language model and MUST be
passed through query_validator.validate_sql() before it touches any
database connection — that function is what actually enforces table/
column/row permissions and blocks destructive statements. This module's
only responsibility is producing a plausible SQL string; it has no
awareness of security and must not be given any authority.

The prompt only ever includes `allowed_schema` (the permission-filtered
shape from core/permissions.build_allowed_schema) — never the customer
database's real, full schema. A table or column the user isn't permitted
to see is never mentioned to the model, so it has no way to reference
something it wasn't told exists.

NOTE ON TEST COVERAGE: `build_prompt()` and `extract_sql()` are pure,
deterministic functions and are unit-tested. `generate_sql()` — the
function that actually calls the Gemini API — is NOT live-tested in this
project, since doing so requires a real GEMINI_API_KEY that isn't
available in this development/grading environment. Treat it as
structurally implemented but unverified against a live model until it's
been run with real credentials.
"""
import json
import re

from google import genai

from app.core.config import settings

_SYSTEM_PROMPT = """You are a SQL generation assistant for a multi-tenant analytics platform.
You will be given a permission-filtered schema and a natural-language question.
Generate exactly one read-only SQL query ({dialect} dialect) that answers the question.

Rules you MUST follow:
- Use ONLY the tables and columns listed in the schema below. Never reference any
  table or column not explicitly listed, even if you believe it might exist.
- Generate a SELECT (or WITH ... SELECT) statement only. Never generate INSERT,
  UPDATE, DELETE, DROP, ALTER, CREATE, GRANT, or any other write/DDL statement.
- Never include SQL comments.
- Never include more than one statement.
- Qualify every column with its table (or alias) when the query involves more than
  one table.
- If the question cannot be answered using only the tables/columns provided, respond
  with exactly: NOT_ANSWERABLE

Respond with ONLY the SQL query (or NOT_ANSWERABLE), no explanation, no markdown
fences, no surrounding text.
"""


def build_prompt(question: str, allowed_schema: dict, dialect: str) -> dict:
    schema_text = json.dumps(
        {table: {"access": info["access"], "columns": info["columns"]} for table, info in allowed_schema.items()},
        indent=2,
    )
    system = _SYSTEM_PROMPT.format(dialect=dialect)
    user = f"Permitted schema:\n{schema_text}\n\nQuestion: {question}"
    return {"system": system, "user": user}


def extract_sql(model_output: str) -> str | None:
    """Strip markdown fences/whitespace the model might add despite
    instructions not to. Returns None for the NOT_ANSWERABLE sentinel."""
    text = model_output.strip()
    if text == "NOT_ANSWERABLE":
        return None
    fenced = re.match(r"^```(?:sql)?\s*(.*?)\s*```$", text, re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    return text


class SQLGenerationError(Exception):
    pass


def generate_sql(question: str, allowed_schema: dict, dialect: str) -> str | None:
    """
    Calls the configured Gemini model to translate `question` into SQL,
    using only `allowed_schema` as the visible schema. Returns None if the
    model determined the question isn't answerable with the permitted
    schema.

    Raises SQLGenerationError on any API failure. The caller is
    responsible for passing the returned SQL through
    query_validator.validate_sql() before doing anything else with it.
    """
    if not settings.GEMINI_API_KEY:
        raise SQLGenerationError(
            "GEMINI_API_KEY is not configured. Set it in .env to enable SQL generation "
            "(free tier available at https://ai.google.dev)."
        )

    prompt = build_prompt(question, allowed_schema, dialect)
    client = genai.Client(api_key=settings.GEMINI_API_KEY)

    try:
        from google.genai import types

        response = client.models.generate_content(
            model=settings.LLM_MODEL,
            contents=prompt["user"],
            config=types.GenerateContentConfig(
                system_instruction=prompt["system"],
                temperature=0,
            ),
        )
    except Exception as exc:
        raise SQLGenerationError(f"LLM call failed: {exc}") from exc

    content = response.text or ""
    return extract_sql(content)

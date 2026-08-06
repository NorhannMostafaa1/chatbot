"""
SQL validation and safety rewriting — the layer standing between whatever
the LLM generates and the customer's database.

Design principles (see also Section 10 of the assignment brief):
  1. Default-deny on statement type: only SELECT/UNION (which covers
     WITH/CTEs, since sqlglot represents `WITH ... SELECT` as a Select
     node with a `with` arg, not a distinct root type) are accepted. Every
     other root node type — Insert, Update, Delete, Drop, Create, Alter,
     Grant, or the catch-all Command node sqlglot falls back to for
     syntax it doesn't have explicit grammar for — is rejected by not
     matching the allowlist. We do not enumerate dangerous types; we
     enumerate the one safe shape and reject everything else.
  2. Exactly one statement. sqlglot.parse() splits on `;`; more than one
     parsed statement is rejected outright (blocks stacked queries).
  3. Every table and column reference is checked against the
     permission-filtered `allowed_schema` (see core/permissions.py) — not
     the customer database's real schema. A table/column that exists in
     the source but wasn't granted to this user is invisible to this
     check, exactly as if it didn't exist.
  4. We always execute the AST's regenerated SQL (`tree.sql(dialect=...)`),
     never the raw input string. Whatever sqlglot silently normalizes
     away — comments, unusual whitespace/encoding — can't smuggle
     anything past validation and into execution, because what gets
     executed is built from the validated tree, not copy-pasted from the
     input.
  5. Row-level filters (from table_permissions.row_filter) are injected
     into the query's WHERE clause automatically; the LLM never writes
     them and cannot remove or alter them, because they're added *after*
     the LLM's SQL has already been parsed and re-rendered.

KNOWN SCOPE LIMITATION (deliberate, not accidental): row-level filter
injection only reaches tables referenced directly in the outermost
SELECT's FROM/JOIN clause. If a table that has a row-level filter is
referenced only inside a subquery or a CTE body, we cannot safely add a
WHERE condition that reaches it (the alias wouldn't be in scope, or the
CTE may already have discarded the filtering column) — so rather than
silently execute a query that looks filtered but isn't, we reject it with
an explicit error asking for the table to be referenced directly. Unqualified
column references in a multi-table query are similarly only checked when
there's exactly one table in play; ambiguous unqualified columns in a
join are not currently resolved to a specific table for permission
checking (documented, not silently ignored — see inline comments).
"""
import re
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp

from app.core.config import settings
from app.core.constants import SQL_BLOCKED_KEYWORDS, SQL_BLOCKED_SCHEMAS
from app.exceptions import UnsafeSQLError

_DIALECT_MAP = {
    "postgresql": "postgres",
    "mysql": "mysql",
    "sqlserver": "tsql",
    "oracle": "oracle",
}

# sqlglot's EXPLAIN grammar support is inconsistent across dialects (it
# falls back to an opaque Command node for some), so we handle EXPLAIN at
# the string level: strip it, validate the remainder as a normal query,
# and re-prepend it to the validated, regenerated SQL.
_EXPLAIN_PREFIX_RE = re.compile(r"^\s*EXPLAIN\b(\s+(ANALYZE|VERBOSE|FORMAT\s+\w+))*\s*", re.IGNORECASE)


@dataclass
class ValidatedQuery:
    sql: str  # the SQL that must actually be executed (AST-regenerated, filters/limit injected)
    referenced_tables: list[str] = field(default_factory=list)
    referenced_columns: list[str] = field(default_factory=list)
    was_explain: bool = False


def get_dialect(database_type: str) -> str:
    return _DIALECT_MAP.get(database_type, "postgres")


def validate_sql(raw_sql: str, database_type: str, allowed_schema: dict[str, dict[str, Any]]) -> ValidatedQuery:
    dialect = get_dialect(database_type)

    is_explain = False
    sql_to_parse = raw_sql
    explain_match = _EXPLAIN_PREFIX_RE.match(raw_sql)
    if explain_match:
        is_explain = True
        sql_to_parse = raw_sql[explain_match.end():]

    if not sql_to_parse.strip():
        raise UnsafeSQLError("No SQL statement found.")

    try:
        statements = [s for s in sqlglot.parse(sql_to_parse, read=dialect) if s is not None]
    except Exception as exc:
        raise UnsafeSQLError(f"Could not parse SQL: {exc}")

    if len(statements) == 0:
        raise UnsafeSQLError("No SQL statement found.")
    if len(statements) > 1:
        raise UnsafeSQLError(
            "Only a single SQL statement is allowed per query (multiple statements were detected)."
        )

    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union)):
        raise UnsafeSQLError(
            f"Statement type '{type(tree).__name__}' is not allowed. "
            f"Only SELECT (including WITH/CTE and UNION) queries are permitted."
        )

    cte_names = {cte.alias.lower() for cte in tree.find_all(exp.CTE) if cte.alias}

    all_table_nodes = list(tree.find_all(exp.Table))
    referenced_tables: list[str] = []
    for table in all_table_nodes:
        table_name = table.name
        if table_name.lower() in cte_names:
            continue  # a CTE alias, not a real table — nothing to check

        schema_name = table.db
        if schema_name and (schema_name.lower() in SQL_BLOCKED_SCHEMAS or schema_name.lower().startswith("pg_")):
            raise UnsafeSQLError(f"Access to schema '{schema_name}' is not allowed.")

        if table_name not in allowed_schema:
            raise UnsafeSQLError(f"Table '{table_name}' is not in the permitted schema for this query.")

        referenced_tables.append(table_name)

    # alias (or bare table name if unaliased) -> real table name, used to
    # resolve qualified column references below.
    alias_to_table: dict[str, str] = {}
    for table in all_table_nodes:
        key = (table.alias or table.name).lower()
        alias_to_table[key] = table.name

    unique_real_tables = {t for t in referenced_tables}
    single_table = next(iter(unique_real_tables)) if len(unique_real_tables) == 1 else None

    referenced_columns: list[str] = []
    for col in tree.find_all(exp.Column):
        col_name = col.name
        table_ref = col.table
        if table_ref:
            real_table = alias_to_table.get(table_ref.lower())
        else:
            # Unqualified column: only safely resolvable when exactly one
            # real table is in play. In a join with unqualified columns,
            # we deliberately do not guess — the LLM prompt should always
            # qualify columns in multi-table queries. We don't reject the
            # query outright here since e.g. `SELECT 1 AS total` has no
            # table at all; we simply skip what we can't verify.
            real_table = single_table

        if real_table is None or real_table.lower() in cte_names:
            continue

        allowed_columns = allowed_schema.get(real_table, {}).get("columns", [])
        if col_name not in allowed_columns:
            raise UnsafeSQLError(f"Column '{col_name}' on table '{real_table}' is not permitted for this query.")
        referenced_columns.append(f"{real_table}.{col_name}")

    _enforce_row_filters(tree, all_table_nodes, allowed_schema)
    _enforce_row_limit(tree, settings.SQL_MAX_ROW_LIMIT)

    rendered = tree.sql(dialect=dialect)
    final_sql = f"EXPLAIN {rendered}" if is_explain else rendered

    # Defense-in-depth: even after all of the above, scan the SQL we're
    # about to execute for blocked keywords as standalone tokens. This
    # catches sqlglot parsing quirks/version differences that might let
    # something unexpected through the type-based checks above.
    _scan_blocked_keywords(rendered)

    return ValidatedQuery(
        sql=final_sql,
        referenced_tables=sorted(unique_real_tables),
        referenced_columns=sorted(set(referenced_columns)),
        was_explain=is_explain,
    )


def _scan_blocked_keywords(sql: str) -> None:
    upper = sql.upper()
    for kw in SQL_BLOCKED_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", upper):
            raise UnsafeSQLError(f"Blocked keyword '{kw}' detected in the query.")


def _direct_from_join_tables(select: exp.Select) -> list[exp.Table]:
    """Tables referenced directly in this SELECT's own FROM/JOIN clauses —
    i.e. NOT inside a subquery or CTE body. This is the only scope where
    row-filter injection via an outer WHERE clause is actually valid SQL."""
    tables: list[exp.Table] = []
    from_clause = select.args.get("from_") or select.args.get("from")
    if from_clause is not None and isinstance(from_clause.this, exp.Table):
        tables.append(from_clause.this)
    for join in select.args.get("joins") or []:
        if isinstance(join.this, exp.Table):
            tables.append(join.this)
    return tables


def _enforce_row_filters(tree, all_table_nodes: list[exp.Table], allowed_schema: dict[str, dict[str, Any]]) -> None:
    direct_tables = _direct_from_join_tables(tree) if isinstance(tree, exp.Select) else []
    direct_ids = {id(t) for t in direct_tables}

    # Reject outright if a row-filtered table is reachable only through a
    # subquery/CTE — see the module-level "KNOWN SCOPE LIMITATION" note.
    unreachable_filtered_tables = sorted({
        t.name for t in all_table_nodes
        if id(t) not in direct_ids and allowed_schema.get(t.name, {}).get("row_filters")
    })
    if unreachable_filtered_tables:
        raise UnsafeSQLError(
            f"Row-level security filters apply to table(s) {unreachable_filtered_tables}, but they are "
            f"only referenced inside a subquery or CTE, where filters cannot be safely enforced. "
            f"Reference them directly in the main FROM/JOIN clause."
        )

    if not direct_tables:
        return

    combined_conditions: list[exp.Expression] = []
    for table_node in direct_tables:
        real_table = table_node.name
        row_filters: list[dict] = allowed_schema.get(real_table, {}).get("row_filters") or []
        if not row_filters:
            continue
        alias = table_node.alias or table_node.name

        or_parts = []
        for grant_filter in row_filters:
            and_parts = [
                exp.EQ(this=exp.column(col, table=alias), expression=_literal(value))
                for col, value in grant_filter.items()
            ]
            if not and_parts:
                continue
            grant_cond = and_parts[0]
            for part in and_parts[1:]:
                grant_cond = exp.And(this=grant_cond, expression=part)
            or_parts.append(grant_cond)

        if or_parts:
            table_cond = or_parts[0]
            for part in or_parts[1:]:
                table_cond = exp.Or(this=table_cond, expression=part)
            combined_conditions.append(exp.Paren(this=table_cond))

    for cond in combined_conditions:
        tree.where(cond, append=True, copy=False)


def _literal(value: Any) -> exp.Expression:
    if isinstance(value, bool):
        return exp.Boolean(this=value)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    return exp.Literal.string(str(value))


def _enforce_row_limit(tree, max_row_limit: int) -> None:
    existing = tree.args.get("limit")
    if existing is not None:
        try:
            existing_value = int(existing.expression.this)
        except (TypeError, ValueError, AttributeError):
            existing_value = None
        if existing_value is not None and existing_value <= max_row_limit:
            return
    tree.limit(max_row_limit, copy=False)

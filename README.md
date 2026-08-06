# Multi-Tenant Text-to-SQL and Document Chat Platform

Backend for a platform that lets authenticated, tenant-scoped users connect
live business databases, upload documents, and ask questions answered from
either source (or both), with permissions enforced at the tenant, table,
column, and row level. See the assignment brief for the full spec.

## Status

This is an active, in-progress implementation. Honest current state:

**Implemented and tested:**
- Application database schema (all 14 entities) as SQLAlchemy models, plus
  generated and verified Alembic migrations (`migrations/versions/`),
  including unique constraints (e.g. `uq_database_table`, `uq_database_column`)
  from the reference schema that the initial model pass had omitted.
- JWT auth: login, refresh, `/me` (`app/api/routes/auth.py`).
- Request-scoped tenant isolation (`app/core/tenant_context.py`).
- Table/column/row permission resolution, including the permission-filtered
  `allowed_schema` shape the SQL agent will consume (`app/core/permissions.py`).
- Credential encryption at rest for customer DB connections (`app/core/encryption.py`).
- Database connections: full CRUD + live connectivity test
  (`app/api/routes/database_connections.py`, `app/services/database/`),
  admin-gated, tenant-isolated, with a pluggable per-database-type adapter
  (`app/services/database/adapters/`) covering PostgreSQL (live-tested
  against a real server), MySQL, Oracle, and SQL Server.
- Schema discovery: `app/services/database/schema_discovery.py` connects to
  a live customer database via SQLAlchemy's dialect-agnostic `Inspector`
  and syncs schemas/tables/columns/PKs/FKs into the metadata cache. Idempotent
  (re-running updates in place rather than duplicating), preserves
  admin-curated flags (`is_sensitive`, `is_enabled`, `description`) across
  re-sync, and removes stale objects when they're dropped at the source.
  Exposed via `POST /sync-schema`, `GET /schemas`, `GET /tables`
  (`app/api/routes/database_schema.py`).
- SQL safety layer (`app/services/database/query_validator.py`): parses
  generated SQL with SQLGlot, default-denies anything that isn't a
  SELECT/WITH/UNION statement, blocks multi-statement input, blocks system
  schemas, checks every table/column against the permission-filtered
  `allowed_schema`, injects row-level filters from `table_permissions`
  into the WHERE clause, enforces/clamps row limits, and always executes
  the AST-regenerated SQL rather than the raw input (so comment-based or
  encoding-based smuggling can't reach execution). Explicitly rejects
  (rather than silently under-protects) queries where a row-filtered
  table is only reachable through a subquery/CTE — see the module
  docstring for the full reasoning.
- Safe query execution (`app/services/database/query_executor.py`): runs
  already-validated SQL with a per-query timeout and a result-payload
  size cap, serializing DB-specific types (Decimal, datetime, UUID) to
  JSON-safe values.
- SQL generation (`app/services/llm/sql_generator.py`): builds a prompt
  from the permission-filtered schema only (never the real database
  schema) and calls the configured LLM — **Gemini** (`ai.google.dev`),
  chosen specifically because it has a genuine free tier (no credit card
  required), unlike OpenAI. **Not live-tested** — this environment has no
  `GEMINI_API_KEY`; only the deterministic prompt-building and
  response-parsing logic is unit-tested.
- File ingestion (`app/services/documents/`): real parsers for PDF
  (`pypdf`, page-aware), DOCX (`python-docx`, section/heading-aware, plus
  table extraction), XLSX (`openpyxl`, sheet + header-aware), CSV, and
  plain text — `parsers/registry.py` dispatches by extension.
  `chunking_service.py` splits parsed pages into overlapping chunks,
  preserving page/section metadata for citations. `upload_service.py`
  validates type/size and stores via a local-disk backend
  (`app/storage/local_storage.py`; S3/MinIO not implemented, same honest
  scoping as the non-Postgres DB adapters). `document_processor.py`
  orchestrates parse → chunk → embed → persist for one file, run
  synchronously today (no Celery worker yet). `retrieval_service.py` runs
  real pgvector cosine-distance similarity search, tenant- and
  knowledge-base-scoped. Exposed via `POST /api/knowledge-bases`,
  `GET /api/knowledge-bases`, `POST /api/knowledge-bases/{id}/files`,
  `POST /api/files/upload`, `GET /api/files`, `GET /api/files/{id}`,
  `DELETE /api/files/{id}`, `POST /api/files/{id}/reprocess`.
- 129 passing tests covering all of the above (`tests/`), including live
  discovery and query execution against a real seeded Postgres database,
  a test that proves row-level filters actually restrict real returned
  data, real PDF/DOCX/XLSX files built and parsed in-memory (not mocked),
  and an end-to-end ingestion test proving pgvector cosine-similarity
  retrieval actually ranks the most relevant real stored chunk first.

**Not yet implemented** (in priority order — see the project plan):
- LangGraph orchestrator tying request classification, a database agent,
  and a document/RAG agent together, plus `/api/chat` (+ streaming).
  SQL generation/validation and document retrieval both exist as
  standalone, tested services but aren't wired into a chat endpoint yet.
- Celery worker tasks (`app/workers/` is currently empty — the `worker`
  service in `docker-compose.yml` will not start successfully until this
  exists; schema sync and document processing both currently run
  synchronously in the request instead of as background jobs).
- S3/MinIO storage backend (`STORAGE_BACKEND=s3`/`minio` is configured
  but not implemented — only `local` works today).

**Known limitations worth knowing about:**
- The MySQL, Oracle, and SQL Server adapters are structurally implemented
  (correct SQLAlchemy URL construction, correct interface) but only the
  PostgreSQL adapter has been live-tested against a real running server —
  there's no MySQL/Oracle/MSSQL server available in this dev environment.
  Test against real instances before trusting them in production.
- SQL Server connectivity additionally requires `pyodbc` plus a Microsoft
  ODBC Driver for SQL Server installed on the host — both are commented
  out / noted in `requirements.txt` rather than hard dependencies, since
  installing the ODBC driver is a system-level step outside pip.
- FastAPI runs each plain (`def`) dependency and endpoint in its own
  threadpool call with an independently-copied `contextvars` snapshot, so
  a `ContextVar` set inside one sync dependency is invisible to a sync
  route handler. The tenant-context dependency chain
  (`get_current_user` → `get_current_tenant_user` → `require_tenant_admin`)
  and every route that depends on `TenantScopedUser`/`TenantAdminUser` are
  therefore `async def`, so they share one asyncio task and the tenant
  context actually propagates. The underlying DB calls are still
  synchronous/blocking SQLAlchemy calls — a deliberate simplification for
  this project's scope, not a production concurrency pattern.
- The SQL validator's row-level filter injection only reaches tables
  referenced directly in the outermost query's FROM/JOIN clause. A
  row-filtered table referenced only inside a subquery or CTE is rejected
  outright (a clear error), not silently under-protected — see the
  docstring in `query_validator.py` for the full reasoning. Similarly,
  unqualified column references in a multi-table join aren't resolved to
  a specific table for permission checking (the generated SQL should
  qualify columns in joins, which the `sql_generator.py` prompt instructs
  it to do).
- `sql_generator.py` and `embedding_service.py`'s actual Gemini API calls
  are unverified against a live model in this environment (no
  `GEMINI_API_KEY` available here) — only their deterministic logic
  (prompt-building/response-parsing for the former, batching/error-handling
  for the latter, with the client call mocked) is tested. Get a free key
  at https://ai.google.dev and set `GEMINI_API_KEY` in `.env` to use them
  for real.
- File processing (`document_processor.py`) runs synchronously inside the
  upload request today, since there's no Celery worker yet. For a large
  PDF or a batch of files this means the HTTP request blocks for as long
  as parsing + embedding takes — acceptable for this project's scope and
  for demoing the pipeline, but the natural next step once
  `app/workers/` exists is to make upload return immediately with
  `processing_status='pending'` and do the actual work in a background
  task, which requires no change to `document_processor.py` itself, just
  where it's called from.

## Requirements

- Python 3.12+
- PostgreSQL 16+ with the `pgvector` and `uuid-ossp` extensions available
  (the Docker image and the migration both handle this automatically —
  you only need these installed manually if running Postgres yourself)
- Docker + Docker Compose (recommended path)

## Quickstart (Docker)

```bash
cp .env.example .env
# Edit .env: at minimum set SECRET_KEY and ENCRYPTION_KEY to real generated values (see below)

docker compose up --build
```

This starts Postgres (with pgvector), Redis, and the API (which runs
`alembic upgrade head` automatically on boot). The API will be available at
`http://localhost:8000`, with interactive docs at `http://localhost:8000/docs`.

The `worker` service is defined in `docker-compose.yml` for when Celery
tasks (file processing, embedding generation) are implemented — it will not
start successfully yet, since `app/workers/celery_app.py` doesn't exist.
Run `docker compose up api postgres redis` to skip it in the meantime.

## Quickstart (local, no Docker)

```bash
python -m venv .venv
source .venv/bin/activate       # or .venv\Scripts\activate on Windows
pip install -r requirements.txt

cp .env.example .env
# Point DATABASE_URL at a local Postgres instance with pgvector + uuid-ossp available.
# Generate real values for SECRET_KEY and ENCRYPTION_KEY (see below).

alembic upgrade head
uvicorn app.main:app --reload
```

## Generating required secrets

```bash
# SECRET_KEY (JWT signing)
python -c "import secrets; print(secrets.token_urlsafe(48))"

# ENCRYPTION_KEY (Fernet key for encrypting customer DB credentials at rest)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put both into `.env`. Never commit real values — `.env` is gitignored;
`.env.example` only contains placeholders.

## Database migrations

Schema changes go through Alembic. After editing a model in `app/models/`:

```bash
alembic revision --autogenerate -m "describe the change"
```

**Always review the generated migration before applying it.** Autogenerate
does not reliably detect every change (e.g. it can omit imports for
non-standard column types like `pgvector`'s `Vector` — the initial
migration required a manual import fix for exactly this reason), and it
cannot know about data migrations you may need alongside a schema change.

```bash
alembic upgrade head      # apply
alembic downgrade -1      # roll back one revision
```

## Running tests

Tests run against a real PostgreSQL database (not SQLite — several column
types used here, like `JSONB`, `UUID`, and `pgvector`'s `Vector`, are
Postgres-specific and don't have faithful SQLite equivalents). **The schema
must already be migrated** — the test suite does not create or drop tables
itself, since doing so against a database with the full schema already
applied causes foreign-key errors when only some tables are recreated.

```bash
# Point this at a disposable test database.
export DATABASE_URL=postgresql://postgres:postgres@localhost:5432/test_db
export ENCRYPTION_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")

alembic upgrade head   # migrate first
pytest -v              # then test
```

Each test runs inside a transaction that's rolled back afterward, so tests
don't interfere with each other or leave data behind.

## Project structure

See the assignment brief's recommended structure. Deviations from it:

- `app/api/dependencies.py` (not `app/dependencies.py`) — grouped with the
  other API-layer concerns since it's exclusively used by route handlers.
- All routers are aggregated in `app/api/router.py` and included into
  `main.py` as a single import, rather than importing each route module
  directly into `main.py`.

## API documentation

Interactive OpenAPI docs are served at `/docs` (Swagger UI) and `/redoc`
once the app is running. Currently documented: `/health`, `/api/auth/login`,
`/api/auth/refresh`, `/api/auth/me`, the full `/api/database-connections`
CRUD + `/test` set, `/api/database-connections/{id}/sync-schema`,
`/schemas`, `/tables` for schema discovery, `/api/knowledge-bases` +
`/api/knowledge-bases/{id}/files`, and the full `/api/files` set
(`/upload`, list, get, delete, `/reprocess`).

## Security notes

- Customer database credentials are encrypted at rest with Fernet
  (`app/core/encryption.py`) before being written to
  `database_connections.encrypted_password`. The decrypted value is never
  logged or returned in an API response.
- Every tenant-scoped request sets a request-local tenant context
  (`app/core/tenant_context.py`); repositories should use
  `apply_tenant_filter()` or `require_current_tenant_id()` rather than
  trusting a tenant_id passed in from the client.
- Permission resolution (`app/core/permissions.py`) is default-deny: a user
  with no matching `table_permissions` row has no access to that table, and
  the LLM-facing `allowed_schema` never includes tables/columns the user
  can't read — the agent cannot leak the existence of data it was never
  told about.

## Acknowledgements

Built against the assignment's reference schema and architecture (Section 7
and Section 4 of the brief). No external code was copied; libraries used
are limited to what's listed in `requirements.txt`.

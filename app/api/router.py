"""
Central API router. Every route module lives under app/api/routes/ and is
registered here. main.py only ever imports `api_router` from this file —
new endpoints should never be wired directly into main.py.

As routes are built out (database_connections, database_schema, files,
knowledge_bases, conversations, chat, permissions, tenants, users), import
and include them here in the same pattern as `auth` and `health` below.
"""
from fastapi import APIRouter

from app.api.routes import auth, database_connections, database_schema, files, health, knowledge_bases

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(database_connections.router)
api_router.include_router(database_schema.router)
api_router.include_router(files.router)
api_router.include_router(knowledge_bases.router)

# --- Not yet implemented — add as each is built ---
# from app.api.routes import tenants, users
# from app.api.routes import conversations, chat, permissions
# api_router.include_router(tenants.router)
# api_router.include_router(users.router)
# api_router.include_router(conversations.router)
# api_router.include_router(chat.router)
# api_router.include_router(permissions.router)

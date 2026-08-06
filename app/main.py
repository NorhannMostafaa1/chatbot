from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.exceptions import register_exception_handlers
from app.logging_config import configure_logging, register_request_id_middleware

configure_logging()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Backend API for the Multi-Tenant Text-to-SQL and Document Chat platform.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_request_id_middleware(app)
register_exception_handlers(app)

app.include_router(api_router)

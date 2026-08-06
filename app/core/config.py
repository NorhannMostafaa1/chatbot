from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Text-to-SQL Platform"
    API_V1_PREFIX: str = "/api"
    ENVIRONMENT: str = "development"  # development | staging | production

    # Application database (stores tenants, users, metadata, conversations, etc.)
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/text_to_sql"

    # JWT auth
    SECRET_KEY: str = "supersecretkey_please_change_in_production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # Fernet key used to encrypt customer database credentials at rest.
    # Generate one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    ENCRYPTION_KEY: str = "changeme_generate_a_real_fernet_key_before_deploying"

    # Redis / Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # LLM (Gemini API — free tier, no credit card required: https://ai.google.dev)
    GEMINI_API_KEY: str = ""
    LLM_MODEL: str = "gemini-2.5-flash-lite"
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSIONS: int = 1024

    # Object storage for uploaded files
    STORAGE_BACKEND: str = "local"  # local | s3 | minio
    LOCAL_STORAGE_PATH: str = "./storage/files"
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET_NAME: str = "text-to-sql-files"
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    S3_REGION: str = "us-east-1"

    # File ingestion limits
    MAX_UPLOAD_SIZE_MB: int = 25
    ALLOWED_UPLOAD_EXTENSIONS: list[str] = [".pdf", ".docx", ".xlsx", ".csv", ".txt"]
    CHUNK_SIZE_TOKENS: int = 500
    CHUNK_OVERLAP_TOKENS: int = 50

    # SQL execution safety limits
    SQL_MAX_ROW_LIMIT: int = 1000
    SQL_QUERY_TIMEOUT_SECONDS: int = 15
    SQL_MAX_RESULT_SIZE_KB: int = 512

    # CORS
    CORS_ALLOW_ORIGINS: list[str] = ["*"]

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

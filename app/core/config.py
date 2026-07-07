from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database (Neon Postgres)
    DATABASE_URL: str

    # JWT
    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_DAYS: int = 7

    # Backblaze B2 (S3-compatible)
    B2_ACCESS_KEY: str = ""
    B2_SECRET_KEY: str = ""
    B2_BUCKET: str = "vaultra-backend"
    B2_ENDPOINT: str = ""

    # CORS
    FRONTEND_URL: str = "http://localhost:3000"

    # Upload limits
    MAX_FILE_SIZE_BYTES: int = 2_147_483_648  # 2 GB

    # Presigned URL expiry (seconds)
    PRESIGNED_URL_EXPIRY: int = 900  # 15 minutes

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()

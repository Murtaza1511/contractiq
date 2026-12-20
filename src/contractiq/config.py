"""Environment configuration. Secrets stay in the environment."""

from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Verified against https://openrouter.ai/api/v1/models on 2026-12-11.
# Both records include response_format and structured_outputs.
PRIMARY_MODEL_ID = "~openai/gpt-luna-latest"
COMPARISON_MODEL_ID = "~openai/gpt-terra-latest"
SCHEMA_VERSION = "1.0.0"
PROMPT_VERSION = "v001"
# Completion cap reserved before a call. These aliases list reasoning
# parameters, so part of this budget may be consumed before the JSON arrives.
OUTPUT_TOKEN_RESERVE = 4096


class ServingBudgetError(ValueError):
    """The serving cap is missing or unusable. Research caps are not a substitute."""


def require_serving_budget(value: Decimal | None) -> Decimal:
    """Return the serving cap. There is no fallback to the research minimum."""
    if value is None:
        raise ServingBudgetError("CONTRACTIQ_SERVING_BUDGET_USD is required to run serving")
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ServingBudgetError("CONTRACTIQ_SERVING_BUDGET_USD must be a finite amount greater than zero")
    return value


class Settings(BaseSettings):
    """Process configuration. Unit tests construct this directly and do not need a key."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    openrouter_api_key: str = Field(default="", alias="OPENROUTER_API_KEY")
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        alias="OPENROUTER_BASE_URL",
    )
    primary_model: str = Field(default=PRIMARY_MODEL_ID, alias="CONTRACTIQ_PRIMARY_MODEL")
    comparison_model: str = Field(
        default=COMPARISON_MODEL_ID,
        alias="CONTRACTIQ_COMPARISON_MODEL",
    )
    pilot_budget_usd: Decimal = Field(default=Decimal("5"), alias="CONTRACTIQ_PILOT_BUDGET_USD")
    dev_eval_budget_usd: Decimal = Field(
        default=Decimal("15"),
        alias="CONTRACTIQ_DEV_EVAL_BUDGET_USD",
    )
    data_dir: Path = Field(default=Path("data"), alias="CONTRACTIQ_DATA_DIR")
    log_level: str = Field(default="INFO", alias="CONTRACTIQ_LOG_LEVEL")
    ocr_min_alnum_chars: int = Field(default=40, alias="CONTRACTIQ_OCR_MIN_ALNUM_CHARS")
    request_timeout_s: float = Field(default=180, alias="CONTRACTIQ_REQUEST_TIMEOUT_S")
    max_retries: int = Field(default=2, alias="CONTRACTIQ_MAX_RETRIES")
    cost_safety_multiplier: Decimal = Field(
        default=Decimal("2"),
        alias="CONTRACTIQ_COST_SAFETY_MULTIPLIER",
    )
    context_token_budget: int = Field(default=180_000, alias="CONTRACTIQ_CONTEXT_TOKEN_BUDGET")
    context_strategy: str = Field(default="full", alias="CONTRACTIQ_CONTEXT_STRATEGY")
    schema_version: str = SCHEMA_VERSION
    prompt_version: str = PROMPT_VERSION
    serving_budget_usd: Decimal | None = Field(default=None, alias="CONTRACTIQ_SERVING_BUDGET_USD")
    serving_lease_seconds: int = Field(default=600, alias="CONTRACTIQ_SERVING_LEASE_SECONDS")
    upload_max_bytes: int = Field(default=64 * 1024 * 1024, alias="CONTRACTIQ_UPLOAD_MAX_BYTES")
    expose_api_docs: bool = Field(default=False, alias="CONTRACTIQ_EXPOSE_API_DOCS")
    tenant_max_documents: int = Field(default=1000, alias="CONTRACTIQ_TENANT_MAX_DOCUMENTS")
    tenant_max_stored_bytes: int = Field(default=1024 * 1024 * 1024, alias="CONTRACTIQ_TENANT_MAX_STORED_BYTES")
    tenant_max_active_jobs: int = Field(default=100, alias="CONTRACTIQ_TENANT_MAX_ACTIVE_JOBS")
    tenant_max_daily_jobs: int | None = Field(default=None, alias="CONTRACTIQ_TENANT_MAX_DAILY_JOBS")
    backup_retention: int = Field(default=7, alias="CONTRACTIQ_BACKUP_RETENTION")
    min_free_bytes: int = Field(default=100 * 1024 * 1024, alias="CONTRACTIQ_MIN_FREE_BYTES")
    service_user: str = Field(default="", alias="CONTRACTIQ_SERVICE_USER")
    blob_grace_seconds: int = Field(default=3600, alias="CONTRACTIQ_BLOB_GRACE_SECONDS")
    backup_max_age_seconds: int = Field(default=172800, alias="CONTRACTIQ_BACKUP_MAX_AGE_SECONDS")
    queue_max_age_seconds: int = Field(default=900, alias="CONTRACTIQ_QUEUE_MAX_AGE_SECONDS")
    glyph_recovery: str = Field(default="off", alias="CONTRACTIQ_GLYPH_RECOVERY")
    database_backend: str = Field(default="sqlite", alias="CONTRACTIQ_DATABASE_BACKEND")
    database_url: str = Field(default="", alias="CONTRACTIQ_DATABASE_URL")
    object_storage_backend: str = Field(default="local", alias="CONTRACTIQ_OBJECT_STORAGE_BACKEND")
    s3_endpoint: str = Field(default="", alias="CONTRACTIQ_S3_ENDPOINT")
    s3_bucket: str = Field(default="", alias="CONTRACTIQ_S3_BUCKET")
    s3_access_key: str = Field(default="", alias="CONTRACTIQ_S3_ACCESS_KEY")
    s3_secret_key: str = Field(default="", alias="CONTRACTIQ_S3_SECRET_KEY")
    s3_region: str = Field(default="us-east-1", alias="CONTRACTIQ_S3_REGION")
    s3_sse: str = Field(default="", alias="CONTRACTIQ_S3_SSE")
    s3_kms_key_id: str = Field(default="", alias="CONTRACTIQ_S3_KMS_KEY_ID")
    require_tls: bool = Field(default=False, alias="CONTRACTIQ_REQUIRE_TLS")
    backup_encrypt: bool = Field(default=False, alias="CONTRACTIQ_BACKUP_ENCRYPT")
    extraction_provider: str = Field(default="openrouter", alias="CONTRACTIQ_EXTRACTION_PROVIDER")
    showcase_ui: bool = Field(default=False, alias="CONTRACTIQ_SHOWCASE_UI")

    @field_validator("glyph_recovery", mode="before")
    @classmethod
    def _glyph_recovery_mode(cls, value: object) -> str:
        if value is None:
            return "off"
        if not isinstance(value, str):
            raise ValueError("CONTRACTIQ_GLYPH_RECOVERY must be off or shadow")
        token = value.strip().lower()
        if token == "":
            return "off"
        if token == "on":
            raise ValueError("CONTRACTIQ_GLYPH_RECOVERY=on is not supported")
        if token not in {"off", "shadow"}:
            raise ValueError("CONTRACTIQ_GLYPH_RECOVERY must be off or shadow")
        return token

    @field_validator("serving_budget_usd", mode="before")
    @classmethod
    def _serving_budget_shape(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            if not value.strip():
                raise ValueError("CONTRACTIQ_SERVING_BUDGET_USD is empty")
            try:
                value = Decimal(value.strip())
            except InvalidOperation:
                raise ValueError("CONTRACTIQ_SERVING_BUDGET_USD is not a decimal amount") from None
        if isinstance(value, float):
            value = Decimal(str(value))
        if isinstance(value, Decimal) and (not value.is_finite() or value <= 0):
            raise ValueError("CONTRACTIQ_SERVING_BUDGET_USD must be a finite amount greater than zero")
        return value

    @field_validator("backup_retention")
    @classmethod
    def _retention_keeps_one(cls, value: int) -> int:
        if value < 1:
            raise ValueError("backup retention must keep at least one completed backup")
        return value

    @field_validator(
        "tenant_max_documents",
        "tenant_max_stored_bytes",
        "tenant_max_active_jobs",
        "min_free_bytes",
        "backup_max_age_seconds",
        "queue_max_age_seconds",
    )
    @classmethod
    def _positive_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("quota and disk thresholds must be greater than zero")
        return value

    @field_validator("database_backend", mode="before")
    @classmethod
    def _database_backend(cls, value: object) -> str:
        if value is None or value == "":
            return "sqlite"
        if not isinstance(value, str):
            raise ValueError("CONTRACTIQ_DATABASE_BACKEND must be sqlite or postgres")
        token = value.strip().lower()
        if token not in {"sqlite", "postgres"}:
            raise ValueError("CONTRACTIQ_DATABASE_BACKEND must be sqlite or postgres")
        return token

    @field_validator("object_storage_backend", mode="before")
    @classmethod
    def _object_storage_backend(cls, value: object) -> str:
        if value is None or value == "":
            return "local"
        if not isinstance(value, str):
            raise ValueError("CONTRACTIQ_OBJECT_STORAGE_BACKEND must be local or s3")
        token = value.strip().lower()
        if token not in {"local", "s3"}:
            raise ValueError("CONTRACTIQ_OBJECT_STORAGE_BACKEND must be local or s3")
        return token

    @field_validator("blob_grace_seconds")
    @classmethod
    def _grace_is_not_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("blob grace period cannot be negative")
        return value

    @field_validator("tenant_max_daily_jobs", mode="before")
    @classmethod
    def _optional_daily(cls, value: object) -> object:
        if value is None or value == "":
            return None
        return value

    @field_validator("extraction_provider", mode="before")
    @classmethod
    def _extraction_provider(cls, value: object) -> str:
        if value is None or value == "":
            return "openrouter"
        if not isinstance(value, str):
            raise ValueError("CONTRACTIQ_EXTRACTION_PROVIDER must be openrouter or offline")
        token = value.strip().lower()
        if token not in {"openrouter", "offline"}:
            raise ValueError("CONTRACTIQ_EXTRACTION_PROVIDER must be openrouter or offline")
        return token

    @field_validator("s3_sse", mode="before")
    @classmethod
    def _s3_sse(cls, value: object) -> str:
        if value is None or value == "":
            return ""
        if not isinstance(value, str):
            raise ValueError("CONTRACTIQ_S3_SSE must be AES256 or aws:kms")
        token = value.strip()
        if token not in {"AES256", "aws:kms"}:
            raise ValueError("CONTRACTIQ_S3_SSE must be AES256 or aws:kms")
        return token

    def __repr__(self) -> str:
        return (
            "Settings("
            f"database_backend={self.database_backend!r}, "
            f"object_storage_backend={self.object_storage_backend!r}, "
            f"require_tls={self.require_tls!r}, "
            f"backup_encrypt={self.backup_encrypt!r}, "
            "secrets=[redacted])"
        )


def get_settings() -> Settings:
    return Settings()

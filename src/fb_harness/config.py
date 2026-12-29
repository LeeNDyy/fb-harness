"""Configuration settings for firebird-agent-harness."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AccessMode(StrEnum):
    """Explicit database access modes inspired by Crystal DBA postgres-mcp."""

    RESTRICTED = "restricted"
    DEV = "dev"
    WRITE = "write"


class HarnessSettings(BaseSettings):
    """Runtime settings loaded from environment variables and optional `.env` file.

    Connection variable names match `rdb-mcp-server` (Red Soft) for seamless compatibility.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Firebird connection parameters (rdb-mcp-server compatible)
    firebird_host: str = Field(default="127.0.0.1", alias="FIREBIRD_HOST")
    firebird_port: int = Field(default=3050, alias="FIREBIRD_PORT")
    firebird_database: str = Field(
        default="/var/lib/firebird/data/erp_eval.fdb",
        alias="FIREBIRD_DATABASE",
    )
    firebird_user: str = Field(default="SYSDBA", alias="FIREBIRD_USER")
    firebird_password: str = Field(default="masterkey", alias="FIREBIRD_PASSWORD")
    firebird_charset: str = Field(default="UTF8", alias="FIREBIRD_CHARSET")

    # Native fbclient library override (optional)
    fb_client_library: str | None = Field(default=None, alias="FB_CLIENT_LIBRARY")

    # Access mode & safety guardrails
    access_mode: AccessMode = Field(default=AccessMode.RESTRICTED, alias="FB_ACCESS_MODE")
    allow_write: bool = Field(default=False, alias="FB_ALLOW_WRITE")
    statement_timeout_sec: int = Field(default=5, ge=1, le=300, alias="FB_STATEMENT_TIMEOUT_SEC")
    max_affected_rows: int = Field(default=100, ge=1, le=100_000, alias="FB_MAX_AFFECTED_ROWS")
    mask_column_patterns: str = Field(
        default=r"(?i)(pass|pwd|secret|token|hash|passport|snils|inn|card_num)",
        alias="FB_MASK_COLUMN_PATTERNS",
    )

    @property
    def dsn(self) -> str:
        """Build a Firebird TCP DSN (`host/port:database`) unless already qualified."""
        db = self.firebird_database.strip()
        is_windows_drive = len(db) > 1 and db[1] == ":"
        if "://" in db or (":" in db and not db.startswith("/") and not is_windows_drive):
            return db
        return f"{self.firebird_host}/{self.firebird_port}:{db}"

    @property
    def write_enabled(self) -> bool:
        """Write operations require double opt-in: access_mode=write AND FB_ALLOW_WRITE=true."""
        return self.access_mode is AccessMode.WRITE and self.allow_write

    def configure_client_library(self) -> str | None:
        """Apply `FB_CLIENT_LIBRARY` (or macOS Firebird.framework) to firebird-driver."""
        from firebird.driver import driver_config

        candidate = (self.fb_client_library or "").strip()
        if not candidate:
            macos_framework = Path(
                "/Library/Frameworks/Firebird.framework/Versions/A/Libraries/libfbclient.dylib"
            )
            if macos_framework.exists():
                candidate = str(macos_framework)

        if candidate:
            driver_config.fb_client_library.value = candidate
            return candidate
        return None


@lru_cache(maxsize=1)
def get_settings() -> HarnessSettings:
    """Return cached runtime settings."""
    return HarnessSettings()

"""Application settings, read from environment variables or a ``.env`` file."""

import re
from typing import Final, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_THIS_COMPUTER: Final = {"localhost", "127.0.0.1", "[::1]"}
# It is in the public code, so everyone knows it.
_KNOWN_PASSWORD: Final = "tablesleuth_dev_password"


class Settings(BaseSettings):
    """Application settings.

    The defaults reach the Compose services from the host. Inside Compose, each container
    gets its own values from ``docker-compose.yml``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Keeps the key and the database password out of error messages.
        hide_input_in_errors=True,
    )

    database_url: str = (
        "postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@127.0.0.1:5434/tablesleuth"
    )
    redis_url: str = "redis://127.0.0.1:6381/0"
    # Host names the app may be opened under, separated by commas. Any other name is refused,
    # because a malicious website can point a name of its own at this computer.
    allowed_hosts: str = "localhost,127.0.0.1"
    # Local folders that may be read, as "recorded=actual" pairs separated by semicolons. Tables
    # record the paths of the machine that wrote them, and those are translated.
    local_folders: str = ""
    # What each DuckDB query may use, such as "1GB". A worker runs CELERY_CONCURRENCY at once.
    duckdb_memory_limit: str = "1GB"
    duckdb_threads: int = Field(default=4, ge=1)
    # Whether whoever signed in may run SQL of their own.
    sql_console: bool = False
    # How long the records of tasks that have ended are kept. 0 keeps them forever.
    tasks_kept_days: int = Field(default=90, ge=0)
    # Where DuckDB's extensions are, or empty for its own place in the user's folder.
    duckdb_extensions_dir: str = ""
    # What people sign in with. The API doesn't start without it. The worker doesn't need it.
    tablesleuth_password: SecretStr = SecretStr("")
    # Lets programs use the API, in an X-API-Key header. Without one, only the password does.
    tablesleuth_api_key: SecretStr = SecretStr("")

    @field_validator("tablesleuth_password")
    @classmethod
    def _hard_to_guess(cls, password: SecretStr) -> SecretStr:
        if 0 < len(password.get_secret_value()) < 12:
            raise ValueError("use at least 12 characters")
        return password

    @field_validator("tablesleuth_api_key")
    @classmethod
    def _usable_in_a_header(cls, key: SecretStr) -> SecretStr:
        if key.get_secret_value() and not re.fullmatch(r"[\w-]{16,}", key.get_secret_value(), re.A):
            raise ValueError("use at least 16 letters, digits, dashes or underscores")
        return key

    @model_validator(mode="after")
    def _own_password_on_a_network(self) -> Self:
        names = {host.strip() for host in self.allowed_hosts.split(",")}
        if names - _THIS_COMPUTER and _KNOWN_PASSWORD in self.database_url:
            raise ValueError(
                "ALLOWED_HOSTS opens the app to other computers, so POSTGRES_PASSWORD must not be "
                "the default one. docs/setup.md says how to change it"
            )
        return self


settings = Settings()

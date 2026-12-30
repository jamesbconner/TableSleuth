"""Application settings, read from environment variables or a ``.env`` file."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings.

    The defaults reach the Compose services from the host. Inside Compose, each container
    gets its own values from ``docker-compose.yml``.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = (
        "postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@127.0.0.1:5434/tablesleuth"
    )
    redis_url: str = "redis://127.0.0.1:6381/0"
    # Host names the app may be opened under, separated by commas. Any other name is refused,
    # because a malicious website can point a name of its own at this computer.
    allowed_hosts: str = "localhost,127.0.0.1"


settings = Settings()

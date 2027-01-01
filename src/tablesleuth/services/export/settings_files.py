"""Writes the settings in use as files, without anything that is secret."""

import json
import os
import re
from collections.abc import Mapping
from typing import Any, Final

from tablesleuth.config import Settings
from tablesleuth.services.inspection.facts import without_secrets

# What is known to be harmless. Anything else is left out, because servers have names of their own
# for passwords, and a list of those would never be complete.
HARMLESS: Final = {
    "audience",
    "client.profile-name",
    "client.region",
    "client.role-arn",
    "client.role-session-name",
    "glue.endpoint",
    "glue.id",
    "glue.max-retries",
    "glue.profile-name",
    "glue.region",
    "glue.retry-mode",
    "glue.skip-archive",
    "namespace-separator",
    "oauth2-server-uri",
    "prefix",
    "resource",
    "rest.signing-name",
    "rest.signing-region",
    "rest.sigv4-enabled",
    "s3.connect-timeout",
    "s3.endpoint",
    "s3.force-virtual-addressing",
    "s3.proxy-uri",
    "s3.region",
    "s3.request-timeout",
    "s3.resolve-region",
    "s3.role-arn",
    "s3.role-session-name",
    "scope",
    "type",
    "uri",
    "warehouse",
}
# docker-compose.yml puts these two settings together.
_FOLDERS: Final = re.compile(r"(?P<tables>[^;]+)=/tables(?:;(?P<others>.*))?")


def _is_harmless(name: str, value: Any) -> bool:
    if name.lower() not in HARMLESS or not isinstance(value, (str, int, float)):
        return False
    text = str(value)
    # An address can have a login before an @, or a key after a question mark. What comes before the
    # @ can have any form, so this leaves out too much rather than too little.
    return without_secrets({name: text})[name] == text and not {"@", "?"} & set(text)


def _yaml(text: str) -> str:
    """Write a text for YAML, which takes it as JSON writes it."""
    return json.dumps(text, ensure_ascii=False)


def catalog_file(catalogs: Mapping[str, Mapping[str, Any]]) -> tuple[str, list[str]]:
    """Return a catalog file for PyIceberg, and the names of what was left out of it."""
    lines: list[str] = []
    left_out = []
    for catalog, properties in sorted(catalogs.items()):
        kept = {name: str(value) for name, value in properties.items() if _is_harmless(name, value)}
        left_out += [f"{name} of the catalog {catalog}" for name in properties if name not in kept]
        if kept:
            lines.append(f"  {_yaml(catalog)}:\n")
            lines += [f"    {name}: {_yaml(value)}\n" for name, value in kept.items()]
    return "".join(["catalog:\n", *lines] if lines else []), left_out


def _quoted(value: str) -> str:
    """Write a value so that Docker Compose reads it as it is."""
    if re.fullmatch(r"[\w.,:;/=\\-]*", value):
        return value
    return "'" + value.replace("'", "\\'") + "'"


def environment_file(settings: Settings) -> tuple[str, list[str]]:
    """Return the settings as for the file ``.env``, and the names of what was left out."""
    values = {
        "ALLOWED_HOSTS": settings.allowed_hosts,
        "AWS_PROFILE": os.environ.get("AWS_PROFILE", ""),
        "AWS_REGION": os.environ.get("AWS_REGION", ""),
        "DUCKDB_MEMORY_LIMIT": settings.duckdb_memory_limit,
        "DUCKDB_THREADS": str(settings.duckdb_threads),
        "SQL_CONSOLE": str(settings.sql_console).lower(),
        "TASKS_KEPT_DAYS": str(settings.tasks_kept_days),
    }
    if folders := _FOLDERS.fullmatch(settings.local_folders):
        values["LOCAL_TABLES_DIR"] = folders["tables"]
        values["PATH_MAPPING"] = folders["others"] or ""
    lines = [f"{name}={_quoted(value)}\n" for name, value in sorted(values.items()) if value]
    left_out = ["TABLESLEUTH_PASSWORD", "POSTGRES_PASSWORD"]
    if settings.tablesleuth_api_key.get_secret_value():
        left_out.append("TABLESLEUTH_API_KEY")
    return "".join(lines), left_out

"""DuckDB's extensions, which are only downloaded the first time."""

import pytest

from tablesleuth.services.queries import duck


@pytest.fixture(scope="session", autouse=True)
def extensions():
    duck.install_extensions()

"""Settings for all tests. Set before anything reads them, and stronger than your .env."""

import os

import pytest

PASSWORD = "only-used-in-tests"
API_KEY = "a-key-that-is-only-used-in-tests"
os.environ["TABLESLEUTH_PASSWORD"] = PASSWORD
os.environ["TABLESLEUTH_API_KEY"] = API_KEY


@pytest.fixture
def with_key():
    """Headers of a program that may use the API."""
    return {"x-api-key": API_KEY}

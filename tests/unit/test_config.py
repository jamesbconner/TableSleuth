"""Tests for the rules about settings."""

import pytest
from pydantic import ValidationError

from tablesleuth.config import Settings

DEFAULT = "postgresql+asyncpg://tablesleuth:tablesleuth_dev_password@postgres:5432/tablesleuth"
OWN = "postgresql+asyncpg://tablesleuth:4kq9dkeiw0@postgres:5432/tablesleuth"


@pytest.mark.parametrize("hosts", ["tables.example", "localhost,tables.example", "*"])
def test_a_network_needs_a_password_of_its_own(hosts):
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD") as error:
        Settings(_env_file=None, allowed_hosts=hosts, database_url=DEFAULT)
    assert "dev_password" not in str(error.value)
    Settings(_env_file=None, allowed_hosts=hosts, database_url=OWN)


def test_this_computer_needs_none():
    Settings(_env_file=None, allowed_hosts="localhost, 127.0.0.1", database_url=DEFAULT)

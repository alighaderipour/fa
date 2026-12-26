"""Pytest configuration: Django DB access, MySQL only."""
import pytest


@pytest.fixture(autouse=True)
def enable_db_access_for_all_tests(db):
    """Every test runs against the real database; never SQLite."""
    pass
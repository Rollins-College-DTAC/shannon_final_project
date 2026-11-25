"""Shared test fixtures. Tests never touch the network or the real database."""
import pytest

from laboriq.demo import demo_records
from laboriq.pipeline import normalize
from laboriq.analytics import weekly_counts


@pytest.fixture(scope="session")
def demo_df():
    return normalize(demo_records(), source="synthetic_demo")


@pytest.fixture(scope="session")
def demo_weekly(demo_df):
    return weekly_counts(demo_df)

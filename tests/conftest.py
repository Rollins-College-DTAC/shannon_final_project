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


@pytest.fixture(autouse=True)
def _never_touch_real_turso(monkeypatch):
    """No test may reach a real Turso database, even if the developer has keys in .env."""
    from laboriq import db
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(db, "_turso_session", None)
    db._schema_ready.clear()

import pytest

from mouse_bluesky.plans import configure


@pytest.fixture(autouse=True)
def no_configuration_applied(monkeypatch):
    """Start every test as a newly opened environment: no configuration applied yet."""
    monkeypatch.setattr(configure, "_applied_config", None)

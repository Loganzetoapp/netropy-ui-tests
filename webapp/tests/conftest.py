"""Shared setup for the dashboard's unit tests."""
import pytest

from webapp import app as app_module


@pytest.fixture(autouse=True)
def launch_checked(monkeypatch):
    """Tests drive the app with TestClient, not serve(), so they mark the
    launch as checked; without it every request gets the 503 that guards
    `uvicorn ... --lifespan off` (webapp/app.py). Tests of that guard set
    it back to False themselves."""
    monkeypatch.setattr(app_module.app.state, "launch_checked", True, raising=False)

import pytest


@pytest.fixture(autouse=True)
def no_live_text(monkeypatch):
    """Preflight reads the live text an edit replaces (the ratchet); tests never reach the platform."""
    from exscriptor import preflight
    monkeypatch.setattr(preflight, "live_before", lambda manifest, api=None: {})

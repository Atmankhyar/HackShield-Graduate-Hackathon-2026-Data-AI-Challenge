import pytest

from vericlaim import vision
from vericlaim.data import load_dataset
from vericlaim.models import AgentError


@pytest.fixture(scope="session")
def dataset():
    return load_dataset()


@pytest.fixture(autouse=True)
def no_real_vision_model(monkeypatch):
    """Tests never call the paid API, even with a key set. Tests that read a photo pass a fake client."""
    def disabled():
        raise AgentError("extraction_failed", "no vision model: disabled in tests")

    monkeypatch.setattr(vision, "get_client", disabled)

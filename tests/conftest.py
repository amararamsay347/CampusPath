import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    """One app instance for the whole run: loading the walkway graph is slow."""
    with TestClient(app) as c:
        yield c


APARTMENTS = ["LAPIS", "TERRAZUL", "109T", "ONE", "IDENT", "4SC"]

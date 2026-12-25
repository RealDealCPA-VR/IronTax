import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def kb():
    from irontax.knowledge import KnowledgeBase
    return KnowledgeBase.load()


@pytest.fixture(scope="session")
def repo_root():
    return Path(__file__).resolve().parents[1]

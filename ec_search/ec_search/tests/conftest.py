from __future__ import annotations

from pathlib import Path

import pytest

from ec_search.loader import load_base
from ec_search.search import Engine

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA


@pytest.fixture(scope="session")
def base():
    return load_base(DATA)


@pytest.fixture(scope="session")
def engine() -> Engine:
    return Engine.load("comply365", DATA)

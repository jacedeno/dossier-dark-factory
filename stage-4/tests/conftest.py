"""Every test's service keeps its durable state in a fresh directory of its own."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    path = tmp_path / "data"
    monkeypatch.setenv("DOSSIER_DATA_DIR", str(path))
    return path

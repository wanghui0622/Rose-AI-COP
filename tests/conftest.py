import os
from pathlib import Path

import pytest


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ROSE_DATA_DIR", str(tmp_path))
    # Reload config/db paths used by the app modules.
    import app.config as config
    import app.db as db

    config.DATA_DIR = tmp_path
    config.DB_PATH = tmp_path / "rose_cop.db"
    db.DATA_DIR = tmp_path
    db.DB_PATH = tmp_path / "rose_cop.db"
    db.init_db()
    return tmp_path

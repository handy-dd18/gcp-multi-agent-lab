from __future__ import annotations

import pytest

from expense.common import faults


@pytest.fixture
def fault_file(tmp_path, monkeypatch):
    """A path for the fault file, wired to FAULT_FILE. The file does not exist until activated."""
    path = tmp_path / "faults.json"
    monkeypatch.setenv(faults.FAULT_FILE_ENV, str(path))
    return path

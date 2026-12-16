"""Shared test isolation for the agent suite."""

import shutil
import tempfile
from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def isolated_agentserver_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep Responses host state out of ``~/.agentserver`` and away from concurrent runs.

    The root stays short because the local state store embeds a long encoded name in
    each file name, which exceeds the Windows path limit under pytest's tmp_path.
    """
    root = tempfile.mkdtemp(prefix="as-")
    monkeypatch.setenv("AGENTSERVER_STATE_ROOT", root)
    try:
        yield
    finally:
        shutil.rmtree(root, ignore_errors=True)

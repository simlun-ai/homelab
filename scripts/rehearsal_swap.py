"""Opt-in swap admission mocks for disposable CI rehearsals only."""

import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch


@contextmanager
def mock_swap_if_active(target: str) -> Generator[None]:
    if os.environ.get("CI_MOCK_SWAP") == "1":
        lines = Path("/proc/swaps").read_text().splitlines()
        if any(line.strip() for line in lines[1:]):
            print(f"CI_MOCK_SWAP=1: mocking {target} for disposable inputs", flush=True)
            with patch(target, return_value=None) as admit:
                yield
            admit.assert_called_once_with()
            return
    yield

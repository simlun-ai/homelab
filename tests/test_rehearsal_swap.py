"""Verify that swap admission stays real unless explicitly mocked with active swap."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from rehearsal_swap import mock_swap_if_active


def admit() -> bool:
    return True


class RehearsalSwapTests(unittest.TestCase):
    def test_swap_admission(self) -> None:
        header = "Filename Type Size Used Priority\n"
        active = header + "/dev/dm-1 partition 100 0 -2\n"
        for flag, inventory, mocked in (
            ("0", active, False),
            ("true", active, False),
            ("1", header, False),
            ("1", active, True),
        ):
            with (
                self.subTest(flag=flag, inventory=inventory),
                patch.dict(os.environ, CI_MOCK_SWAP=flag),
                patch("builtins.print"),
                patch.object(Path, "read_text", return_value=inventory),
                mock_swap_if_active(f"{__name__}.admit"),
            ):
                self.assertIs(admit(), None if mocked else True)
            self.assertTrue(admit())

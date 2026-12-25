import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
from cases import CASES  # noqa: E402


@pytest.mark.parametrize("name", list(CASES))
def test_case(name):
    ok, seen = CASES[name]["fn"]()
    assert ok, seen


@pytest.mark.parametrize("name", [n for n, c in CASES.items() if c["off"]])
def test_fault_is_reproduced_without_the_guard(name):
    ok, seen = CASES[name]["fn"](off=True)
    assert not ok, f"guard off but nothing went wrong: {seen}"

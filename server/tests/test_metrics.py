import pytest

from dt_server.metrics import cer


def test_cer_basic():
    assert cer("abc", "abd") == pytest.approx(1 / 3)
    assert cer("", "") == 0.0
    assert cer("abc", "abc") == 0.0
    assert cer("x", "") == 1.0

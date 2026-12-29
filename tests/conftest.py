import pytest

from reliability.executor import reset_reliability_state


@pytest.fixture(autouse=True)
def _reset_reliability():
    reset_reliability_state()
    yield
    reset_reliability_state()

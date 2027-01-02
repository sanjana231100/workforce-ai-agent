import pytest

from evals.red_team import tenant_fixture
from guardrails.tenancy import default_context, tenant_scope
from reliability.executor import reset_reliability_state


@pytest.fixture(autouse=True)
def _reset_reliability():
    reset_reliability_state()
    yield
    reset_reliability_state()


@pytest.fixture(autouse=True)
def _default_tenant():
    with tenant_scope(default_context()):
        yield


@pytest.fixture
def tenants():
    with tenant_fixture() as path:
        yield path

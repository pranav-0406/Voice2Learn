"""Shared fixtures."""

import pytest

from app.api.dependencies import get_current_student
from app.core.throttle import sign_in_throttle
from app.main import app


@pytest.fixture(autouse=True)
def fresh_throttle():
    sign_in_throttle.reset()


@pytest.fixture
def signed_in():
    """Skip sign-in for tests about something else. test_authorization.py covers the real checks."""
    app.dependency_overrides[get_current_student] = lambda: {"id": "test-learner"}
    yield
    app.dependency_overrides.pop(get_current_student, None)

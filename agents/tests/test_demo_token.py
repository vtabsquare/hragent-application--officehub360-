"""The public demo login's token (L3, signed with the shared secret) must be refused by the agents service."""
from types import SimpleNamespace

import jwt
import pytest

from agents.api.app import create_app

SECRET = "test-secret-" * 6


def _client():
    settings = SimpleNamespace(jwt_secret=SECRET, jwt_algorithm="HS512", auth_bypass=False, cors_origins="*")

    class Store:
        def notifications_for(self, *a, **k):
            return []

    return create_app(SimpleNamespace(settings=settings, store=Store(),
                                      watch=SimpleNamespace(rows=lambda user: []))).test_client()


def _get(claims):
    token = jwt.encode({"access_level": "L3", "is_admin": True, **claims}, SECRET, algorithm="HS512")
    return _client().get("/agents-api/me/notifications", headers={"Authorization": f"Bearer {token}"}).status_code


@pytest.mark.parametrize("claims", [{"employee_id": "DEMO001", "is_demo": True}, {"employee_id": "demo001"},
                                    {"employee_id": "EMP001", "is_demo": True}])
def test_demo_token_is_refused(claims):
    assert _get(claims) == 401


def test_real_token_still_works():
    assert _get({"employee_id": "EMP001"}) == 200

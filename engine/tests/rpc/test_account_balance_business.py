"""The renderer balance read uses the active profile's selected business."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from zylch.rpc import account


@pytest.mark.parametrize("saved", ["business+two & co", "", "  "])
@pytest.mark.parametrize("status", [200, 401])
def test_balance_forwards_saved_selection_and_preserves_response(
    monkeypatch, tmp_path, saved, status
):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    monkeypatch.setenv("SMS_BUSINESS_ID", "ambient")
    (tmp_path / ".env").write_text(f'SMS_BUSINESS_ID="{saved}"\n')
    monkeypatch.setattr(account, "require_session", lambda: SimpleNamespace(id_token="fixture"))
    seen = []

    def respond(request):
        seen.append(
            (request.method, request.url.path, dict(request.url.params), request.headers["auth"])
        )
        return httpx.Response(status, json={"balance_credits": 9, "future_field": True})

    http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(account.httpx, "AsyncClient", lambda **kwargs: http)
    result = asyncio.run(account.account_balance({}, None))
    params = {"business_id": saved} if saved.strip() else {}
    assert seen == [("GET", "/api/desktop/llm/balance", params, "fixture")]
    assert result == (
        {"error": "auth_expired"} if status == 401 else {"balance_credits": 9, "future_field": True}
    )

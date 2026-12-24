"""A client that WhatsApp refuses as outdated must say so in ``whatsapp.status``.

Drives neonize's real event registry: the refusal arrives the way the Go
library delivers it, by event code.
"""

import asyncio

import pytest

from zylch.rpc import whatsapp_actions as wa
from zylch.whatsapp import client as client_mod


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setenv("ZYLCH_PROFILE_DIR", str(tmp_path))
    (tmp_path / "whatsapp.db").write_bytes(b"")
    monkeypatch.setattr(wa, "_refused", None)
    monkeypatch.setattr(wa, "_resolve_owner_id", lambda: "owner")
    monkeypatch.setattr("zylch.storage.Storage.get_instance", lambda: object())


def _status():
    return asyncio.run(wa.whatsapp_status({}, notify=lambda *a: None))


def _answer_with(monkeypatch, event_type):
    """Make connect() deliver ``event_type`` through the registered handler."""

    def connect(self, blocking=True):
        self._init_client()
        code = client_mod.EVENT_TO_INT[event_type]
        self._client.event.list_func[code](self._client, event_type())

    monkeypatch.setattr(client_mod.WhatsAppClient, "connect", connect)


def test_refusal_is_reported_and_ends_the_attempt(session, monkeypatch):
    _answer_with(monkeypatch, client_mod.ClientOutdatedEv)

    result = asyncio.run(wa.whatsapp_connect({}, notify=lambda *a: None))

    assert result["ok"] is False
    assert "outdated" in result["reason"]
    assert _status() == {"connected": False, "has_session": True, "refused": "client_outdated"}


def test_no_refusal_no_field(session):
    assert _status() == {"connected": False, "has_session": True}

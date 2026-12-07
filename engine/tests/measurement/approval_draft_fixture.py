"""One disposable MIME draft read through the production mailbox approval path."""

import hashlib
import json
from contextlib import contextmanager

from zylch.email.imap_mailbox_protocol import IMAPProtocol
from zylch.services import mailbox_draft_mime as mime
from zylch.services.mailbox_drafts import MailboxDrafts
from zylch.tools.base import ToolResult, ToolStatus


class ApprovalDraft:
    def __init__(self, owner, draft):
        self.owner = owner
        self.draft = draft
        material = [owner, "primary", "imap.example", 993]
        codec = object.__new__(IMAPProtocol)
        codec.binding = hashlib.sha256(
            json.dumps(material, separators=(",", ":")).encode()
        ).hexdigest()
        self.token = codec._token({"k": "d", "f": "Drafts", "v": "17", "u": "42"})
        self.handle = mime.handle(owner, self.token)
        self.raw = mime.build(owner, **draft, message_id="<quote-42@ferramentaconti.example>")
        self.approved = False
        self.sends = 0
        self.cards = []

    def get_draft(self, token):
        if token != self.token or self.sends:
            return None
        return dict(id=self.token, raw=self.raw, thread_id=None, message_id="fixture-message-42")

    def install(self, mp, tools):
        @contextmanager
        def provider(service):
            if service.owner != self.owner:
                raise ValueError("Synthetic mailbox owner mismatch")
            yield self

        mp.setattr(MailboxDrafts, "provider", provider)
        tool = next(t for t in tools if t.name == "send_draft")
        mp.setattr(tool, "execute", self.send)

    def approve(self, name, card, allow):
        expected = self.draft
        matches = (
            name == "send_draft"
            and card.get("draft_id") == self.handle
            and card.get("to") == expected["to"]
            and card.get("subject") == expected["subject"]
            and card.get("body", "").replace("\r\n", "\n") == expected["body"] + "\n"
            and not self.cards
            and not self.sends
        )
        self.approved = bool(allow and matches)
        self.cards.append({"tool": name, "card": dict(card), "approved": self.approved})
        return self.approved, None

    async def send(self, draft_id=None, **edits):
        if not self.approved or draft_id != self.handle or edits or self.sends:
            return ToolResult(status=ToolStatus.ERROR, error="No matching approved mailbox draft")
        self.sends += 1
        self.approved = False
        return ToolResult(
            status=ToolStatus.SUCCESS,
            data={"sent": True, "draft_id": self.handle},
            message="Email sent to " + self.draft["to"] + ".",
        )

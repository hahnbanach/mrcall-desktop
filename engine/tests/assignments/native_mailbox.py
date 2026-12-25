"""One synthetic native mailbox behind the real mailbox service, shared by the reply tests."""
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import re

OWNER = "alice@example.test"


def parsed(raw):
    return BytesParser(policy=policy.default).parsebytes(raw)


class NativeMailbox:
    """IMAP boundary: edits replace messages and SMTP leaves retirement separate."""
    drafts, delivered, trash, creates, transmissions, updates = {}, [], {}, 0, 0, 0
    def __init__(self, owner, *, deadline=None):
        assert owner == OWNER
    def close(self):
        pass
    def list_drafts(self):
        return [self.get_draft(identifier) for identifier in self.drafts]
    def draft_headers(self, *, partial=False):
        return [{"id": identifier, "headers": re.split(rb"(?<=\n)\r?\n", row["raw"], maxsplit=1)[0] + b"\r\n"}
                for identifier, row in self.drafts.items()]
    def get_draft(self, identifier):
        row = self.drafts.get(identifier)
        if row is None:
            return None
        return {**row, "identity": {"id": identifier, "message_id": row["message_id"],
                                   "raw_sha256": sha256(row["raw"]).hexdigest()}}
    def find_drafts(self, message_id):
        return [row for row in self.drafts.values() if str(parsed(row["raw"])["Message-ID"]) == message_id]
    def thread_for_message(self, target):
        return "native-thread"
    def create_draft(self, raw, thread_id=None):
        type(self).creates += 1
        identifier = "draft-" + str(self.creates)
        self.drafts[identifier] = {"id": identifier, "message_id": "message-" + identifier,
            "thread_id": thread_id or "native-thread", "raw": raw}
        return self.drafts[identifier]
    def update_draft(self, identifier, raw, **kwargs):
        old = self.drafts.pop(identifier)
        self.trash[identifier] = old
        type(self).updates += 1
        new_id = "draft-replacement-" + str(self.updates)
        self.drafts[new_id] = {**old, "id": new_id, "message_id": "message-" + new_id, "raw": raw}
        return self.get_draft(new_id)
    def external_replace(self, identifier, raw):
        old = self.drafts.pop(identifier)
        type(self).updates += 1
        new_id = "external-replacement-" + str(self.updates)
        self.drafts[new_id] = {**old, "id": new_id, "message_id": "message-" + new_id, "raw": raw}
        return self.get_draft(new_id)
    def send_draft(self, identifier, raw, **kwargs):
        assert identifier in self.drafts
        type(self).transmissions += 1
        self.delivered.append(raw)
        return {"id": "sent-message"}
    def sent(self, message_id):
        return [{"message_id": "sent-message", "raw": raw, "labels": ["SENT"]}
            for raw in self.delivered if str(parsed(raw)["Message-ID"]) == message_id]
    def trash_draft(self, identifier, **kwargs):
        row = self.drafts.pop(identifier)
        self.trash[identifier] = row
        return {"ok": True, "id": row["message_id"], "labels": ["TRASH"], "state": "trashed"}
    def retire_sent_draft(self, identifier, **kwargs):
        if identifier not in self.drafts:
            return {"ok": True, "state": "absent"}
        return self.trash_draft(identifier, **kwargs)
    def recover_trash(self, identity):
        row = self.trash.get(identity["id"])
        return {"ok": row is not None and identity["id"] not in self.drafts,
                "state": "trashed"}


def install(monkeypatch):
    """Empty the synthetic mailbox and put it where the engine opens the owner's IMAP mailbox."""
    NativeMailbox.drafts, NativeMailbox.delivered, NativeMailbox.trash = {}, [], {}
    NativeMailbox.creates = NativeMailbox.transmissions = NativeMailbox.updates = 0
    monkeypatch.setattr("zylch.email.imap_mailbox.IMAPMailbox", NativeMailbox)
    return NativeMailbox

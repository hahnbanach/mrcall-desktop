"""Public, content-free failures from the mailbox transport."""


class MailboxProviderError(Exception):
    """A technical mailbox refusal, with explicit non-dispatch evidence."""

    code = -32030

    def __init__(self, reason: str, *, non_dispatch: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.non_dispatch = non_dispatch


class MailboxSourceMissing(MailboxProviderError):
    """Provisional exact zero-hit, still requiring a qualified closed observation."""

    def __init__(self, source_message_id: str, binding: str) -> None:
        super().__init__("imap_source_inventory_incomplete")
        self.source_message_id = source_message_id
        self.binding = binding
        self.exact_count = 0


class IncompleteProviderObservation(MailboxProviderError):
    """Finite, content-free reason for an unrecognized absence conversation."""

    REASONS = frozenset("imap_observation_" + kind for kind in (
        "sequence", "completion", "line", "status", "response_code", "number",
        "flags", "capability", "list", "selection", "search", "fetch", "logout", "bound"))

    def __init__(self, kind: str) -> None:
        reason = "imap_observation_" + kind
        if reason not in self.REASONS:
            raise ValueError("Unknown observation refusal kind")
        super().__init__(reason)

    @classmethod
    def recognizes(cls, reason):
        return isinstance(reason, str) and reason in cls.REASONS

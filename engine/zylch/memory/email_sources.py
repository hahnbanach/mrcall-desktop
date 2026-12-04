"""Readable archive originals behind a visible memory card."""

from sqlalchemy import select

from zylch.memory.scope import blob_visible
from zylch.storage.models import Blob, Email, EmailBlob
from zylch.storage.storage import _active_mailboxes

PAGE_SIZE = 4


def linked_email_ids(owner, company_key, blob_id):
    return (
        select(EmailBlob.email_id)
        .join(Blob, Blob.id == EmailBlob.blob_id)
        .where(
            blob_visible(owner, company_key),
            EmailBlob.company_key == company_key,
            EmailBlob.owner_id == owner,
            EmailBlob.blob_id == blob_id,
        )
    )


def email_source_page(company, archive, *, owner, company_key, blob_id, after_email_id=""):
    links = (
        linked_email_ids(owner, company_key, blob_id)
        .where(EmailBlob.email_id > after_email_id)
        .order_by(EmailBlob.email_id)
    )
    messages = []
    with company.execute(links).scalars() as ids:
        for batch in ids.partitions(64):
            headers = archive.execute(
                select(Email.id, Email.date, Email.subject)
                .where(
                    Email.id.in_(batch),
                    Email.owner_id == owner,
                    Email.mailbox_id.in_(_active_mailboxes(owner)),
                )
                .order_by(Email.id)
                .limit(PAGE_SIZE + 1 - len(messages))
            )
            for row in headers:
                if len(messages) == PAGE_SIZE:
                    return {"messages": messages, "next_after_email_id": messages[-1]["email_id"]}
                messages.append(
                    {
                        "email_id": row.id,
                        "date": row.date.date().isoformat(),
                        "subject": (row.subject or "")[:160],
                    }
                )
    return {"messages": messages, "next_after_email_id": None}

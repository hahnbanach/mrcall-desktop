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


def email_source_page(
    company, archive, *, owner, company_key, blob_id, after_email_id="", excerpt_query=""
):
    links = (
        linked_email_ids(owner, company_key, blob_id)
        .where(EmailBlob.email_id > after_email_id)
        .order_by(EmailBlob.email_id)
    )
    from zylch.services.source_ranking import passage, ranked_positions, terms

    words = terms(excerpt_query)
    messages = []
    with company.execute(links).scalars() as ids:
        for batch in ids.partitions(64):
            headers = archive.execute(
                select(
                    Email.id,
                    Email.date,
                    Email.subject,
                    *([Email.body_plain, Email.snippet] if excerpt_query else []),
                )
                .where(
                    Email.id.in_(batch),
                    Email.owner_id == owner,
                    Email.mailbox_id.in_(_active_mailboxes(owner)),
                )
                .order_by(Email.id)
                .limit(None if excerpt_query else PAGE_SIZE + 1 - len(messages))
            )
            for row in headers:
                if not excerpt_query and len(messages) == PAGE_SIZE:
                    return {"messages": messages, "next_after_email_id": messages[-1]["email_id"]}
                messages.append(
                    {
                        "email_id": row.id,
                        "date": row.date.date().isoformat(),
                        "subject": (row.subject or "")[:160],
                        **(
                            {"excerpt": passage(row.body_plain or row.snippet, words, 256)}
                            if excerpt_query
                            else {}
                        ),
                    }
                )
    if excerpt_query:
        order = ranked_positions(
            excerpt_query, [r["subject"] + " " + r["excerpt"] for r in messages]
        )
        messages = [messages[i] for i in order[:PAGE_SIZE]]
    return {"messages": messages, "next_after_email_id": None}

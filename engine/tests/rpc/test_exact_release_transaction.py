"""The exact CAS admits the stored row as it was read, and nothing else."""

import pytest
from tests.rpc import test_exact_drafts as exact_tests

from zylch.storage.storage import Storage
from zylch.storage.models import Draft
from zylch.storage import database as db
from zylch.services.exact_draft_transaction import locked_row, session
from zylch.services.task_assignment_types import AssignmentError

OWNER, ID, row = exact_tests.OWNER, exact_tests.ID, exact_tests.row


def test_an_unchanged_row_is_admitted_and_can_be_deleted(row):
    with locked_row(OWNER, ID, row) as admitted:
        assert admitted == row
        with session() as current:
            current.delete(current.query(Draft).filter_by(owner_id=OWNER, id=ID).one())
    with db.get_session() as current:
        assert current.query(Draft).count() == 0


def test_a_retired_send_claim_never_takes_the_row(row):
    """Private claims are retired: they authorize nothing and cannot make an exact snapshot stale."""
    assert Storage.get_instance().claim_draft_for_send(OWNER, ID) is False
    with locked_row(OWNER, ID, row) as admitted:
        assert admitted["status"] == "draft"


@pytest.mark.parametrize(
    "field,value", [("owner_id", "other@example.test"), ("body", "changed"), ("status", "sent")]
)
def test_full_row_compare_rejects_changed_authority_or_content(row, field, value):
    with db.get_session() as current:
        setattr(current.query(Draft).filter_by(id=ID).one(), field, value)
    with pytest.raises(AssignmentError):
        with locked_row(OWNER, ID, row):
            pytest.fail("Changed persisted row admitted")

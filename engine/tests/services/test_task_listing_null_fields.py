"""A stored task whose suggested_action or reason is NULL lists without error.

Support's /process summary once ended in "'NoneType' object has no attribute
'strip'" because 14 open tasks had a NULL suggested_action.
"""

from zylch.services.command_handlers import format_task_items


def test_null_action_or_reason_does_not_break_the_listing():
    tasks = [
        {"id": "a", "urgency": "high", "contact_email": "a@example.test",
         "suggested_action": None, "reason": None},
        {"id": "b", "urgency": "high", "contact_email": "b@example.test",
         "suggested_action": "Reply with the quote", "reason": None},
    ]
    text = format_task_items(tasks)
    assert "Reply with the quote" in text

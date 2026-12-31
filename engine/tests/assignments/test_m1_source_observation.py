from email import policy
from email.parser import BytesParser
import re

import pytest

from test_mailbox_caller_journey import journey, publish_instructions, source_wire, scheduled_rpc, ROOT, OWNER
from zylch.email.imap_mailbox import IMAPMailbox as RealMailbox
from zylch.email.imap_client import IMAPClient
from zylch.storage import database as db
from zylch.storage.models import Email


# HEADER searches are case-insensitive; neither ID equals the exact source.
MATCHING_IDS = (ROOT.upper(), ROOT[:2].upper() + ROOT[2:])


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('case', ['field_name', 'control_byte', 'mixed_endings', 'invalid_utf8', 'valid_utf8',
                                 'truncated_header', 'header_only', 'header_size_mismatch_larger',
                                 'header_size_mismatch_smaller', 'body_size_mismatch_larger',
                                 'body_size_mismatch_smaller'])
def test_missing_source_refuses_malformed_candidate_header_block(env, journey, monkeypatch, gmail, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    if not gmail:
        mailbox.wire.capabilities = (b'UIDPLUS', b'MOVE')
    raw = b'Message-ID: ' + MATCHING_IDS[0].encode() + b'\r\n' + {
        'field_name': b'Message-ID : ' + ROOT.encode() + b'\r\n\r\n',
        'control_byte': b'Subject: Fixture\x00\r\n\r\n',
        'mixed_endings': b'\nMessage-ID: ' + ROOT.encode() + b'\r\n\r\n',
        'invalid_utf8': b'X-Fixture: \xff\r\n\r\n',
        'valid_utf8': b'X-Fixture: \xc3\xa9\r\n\r\n',
    }.get(case, b'')
    if case == 'truncated_header':
        raw = raw[:-2]
    elif case.startswith('body_size_mismatch'):
        raw += b'\r\nSynthetic body\r\n'
    elif case != 'header_only' and not case.startswith('header_size_mismatch'):
        raw += b'Synthetic body\xff\r\n'
    if 'size_mismatch' in case:
        mailbox.wire.size_gap = -100 if case.endswith('larger') else 1
    message = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
    assert str(message['Message-ID']) == MATCHING_IDS[0]
    if case == 'field_name':
        assert message.defects
    mailbox.wire.add(raw, 'All')
    original_uid = mailbox.wire.uid

    def candidate(command, *args):
        if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
            return 'OK', [' '.join(mailbox.wire.rows[mailbox.wire.folder]).encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(mailbox.wire, 'uid', candidate)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if case in ('valid_utf8', 'header_only') or gmail and 'size_mismatch' in case:
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize('gmail,duplicate', [(True, 'same'), (True, 'padded'), (True, None), (False, None)])
def test_missing_source_refuses_conflicting_native_identity(env, journey, monkeypatch, gmail, duplicate):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    if not gmail:
        mailbox.wire.capabilities = (b'UIDPLUS', b'MOVE')
    one = mailbox.wire.add(f'Message-ID: {MATCHING_IDS[0]}\r\n\r\n'.encode(), 'All')
    two = mailbox.wire.add(f'Message-ID: {MATCHING_IDS[1]}\r\n\r\n'.encode(), 'All')
    if duplicate:
        native_id = mailbox.wire.rows['All'][one]['gid']
        mailbox.wire.rows['All'][two]['gid'] = '0' + native_id if duplicate == 'padded' else native_id
    original_uid = mailbox.wire.uid

    def candidate(command, *args):
        if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
            return 'OK', [' '.join(mailbox.wire.rows[mailbox.wire.folder]).encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(mailbox.wire, 'uid', candidate)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if duplicate:
        assert 'error' in response, response
    else:
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('case', ['tab', 'vertical_tab', 'first_only', 'second_only', 'candidate_space', 'clean'])
def test_missing_source_requires_valid_search_response(env, journey, monkeypatch, gmail, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    if not gmail:
        mailbox.wire.capabilities = (b'UIDPLUS', b'MOVE')
    if case == 'candidate_space':
        mailbox.wire.add(b'Message-ID: <another@example.test>\r\n\r\n', 'All')
    original_uid = mailbox.wire.uid
    searches = 0

    def candidate(command, *args):
        nonlocal searches
        if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
            searches += 1
            data = ' '.join(mailbox.wire.rows[mailbox.wire.folder]).encode()
            if case == 'tab' or case == 'first_only' and searches == 1 or case == 'second_only' and searches == 2:
                data += b'\t'
            elif case == 'vertical_tab':
                data += b'\x0b'
            elif case == 'candidate_space':
                data += b' '
            return 'OK', [data]
        return original_uid(command, *args)

    monkeypatch.setattr(mailbox.wire, 'uid', candidate)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert searches == 2
    if case == 'clean':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize(('case', 'bad_pass'), [
    ('uidvalidity_zero', 0), ('uidvalidity_overflow', 0), ('uidvalidity_padded', 0),
    ('uidvalidity_zero', 1), ('uidvalidity_zero', 2),
    ('literal_all_duplicate', 0), ('literal_all_duplicate', 1), ('literal_all_duplicate', 2),
    ('incomplete_selection', 0), ('incomplete_selection', 1), ('incomplete_selection', 2),
    ('malformed_list', 1), ('duplicate_name', 2), ('unselectable_all', 2), ('trash_all', 1), ('junk_all', 2),
    ('count_padded', 0), ('count_overflow', 0), ('count_duplicate', 0), ('count_wrong', 0),
    ('count_changed', 2), ('stale_uidvalidity', 1), ('stale_uidvalidity', 2),
    ('stale_list', 1), ('stale_list', 2), ('stale_search', 1), ('stale_search', 2),
    ('racing_exists', 1), ('racing_exists', 2), ('racing_uidvalidity', 2), ('racing_expunge', 2),
    ('racing_vanished', 1), ('read_write', 2), ('clean', 0), ('atom_name', 0),
])
def test_missing_source_requires_complete_folder_observations(env, journey, monkeypatch, gmail, case, bad_pass):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    if case == 'count_wrong':
        wire.add(b'Message-ID: <another@example.test>\r\n\r\n', 'All')
    if case == 'literal_all_duplicate':
        wire.rows['Other'] = {}
        wire.validity['Other'] = '123'
        wire.add(mailbox.original, 'Other')
    original_list, original_select, original_uid = wire.list, wire.select, wire.uid
    lists = selections = 0

    def affected(number):
        return number == bad_pass or not bad_pass

    if case == 'stale_uidvalidity':
        wire.untagged_responses['UIDVALIDITY'] = [wire.validity['All'].encode()]
    if case == 'stale_list' and bad_pass == 1:
        wire.untagged_responses['LIST'] = original_list()[1]

    def folders():
        nonlocal lists
        lists += 1
        status, rows = original_list()
        if not affected(lists):
            return status, rows
        if case == 'literal_all_duplicate':
            rows = [row for row in rows if not row.endswith(b'"Other"')]
            rows.extend([(b'(\\All) "/" {5}', b'Other'), b''])
        elif case == 'malformed_list':
            rows.append(b'(\\All) "/"')
        elif case == 'duplicate_name':
            rows.append(b'(\\HasNoChildren) "/" All')
        elif case in ('unselectable_all', 'trash_all', 'junk_all'):
            role = {'unselectable_all': b'\\Noselect', 'trash_all': b'\\Trash', 'junk_all': b'\\Junk'}[case]
            rows = [row.replace(b'(\\All)', b'(\\All ' + role + b')') for row in rows]
        elif case == 'atom_name':
            rows = [row.replace(b'"All"', b'All') for row in rows]
        elif case == 'stale_list':
            rows = wire.untagged_responses.pop('LIST')
        return status, rows

    def select(folder, readonly=False):
        nonlocal selections
        previous = wire.untagged_responses.get('UIDVALIDITY')
        status, count = original_select(folder, readonly=readonly)
        if wire.folder != 'All':
            return status, count
        selections += 1
        if affected(selections):
            if case.startswith('uidvalidity_'):
                wire.untagged_responses['UIDVALIDITY'] = [{
                    'uidvalidity_zero': b'0', 'uidvalidity_overflow': b'4294967296',
                    'uidvalidity_padded': b'0007'}[case]]
            elif case == 'stale_uidvalidity':
                wire.untagged_responses['UIDVALIDITY'] = previous
            elif case == 'incomplete_selection':
                count = [None]
            elif case.startswith('count_'):
                count = {'count_padded': [b'00'], 'count_overflow': [b'4294967296'],
                         'count_duplicate': [b'0', b'0'], 'count_wrong': [b'0'],
                         'count_changed': [b'1']}[case]
            elif case == 'stale_search':
                wire.untagged_responses['SEARCH'] = [b'']
            elif case == 'read_write':
                wire.untagged_responses['READ-WRITE'] = [b'']
            wire.untagged_responses['EXISTS'] = count
        return status, count

    def inventory(command, *args):
        if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
            if case == 'stale_list' and selections == 1 and bad_pass == 2:
                wire.untagged_responses['LIST'] = original_list()[1]
            if affected(selections):
                if case == 'racing_exists':
                    wire.untagged_responses['EXISTS'].append(b'1')
                elif case == 'racing_uidvalidity':
                    wire.untagged_responses['UIDVALIDITY'] = [b'99']
                elif case in ('racing_expunge', 'racing_vanished'):
                    wire.untagged_responses[case.removeprefix('racing_').upper()] = [b'1']
                elif case == 'stale_search':
                    return 'OK', wire.untagged_responses.pop('SEARCH')
            return 'OK', [' '.join(wire.rows[wire.folder]).encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'list', folders)
    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', inventory)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    # The real parser clears stale UIDVALIDITY at EXAMINE, so it can refuse
    # the first selection before reaching the second scan.
    expected_passes = 1 if case == "stale_uidvalidity" and bad_pass == 1 else 2
    assert selections == lists == expected_passes
    if case in ('clean', 'atom_name'):
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('code', ['UIDNEXT', 'HIGHESTMODSEQ'])
@pytest.mark.parametrize('case', ['stable', 'changed', 'zero', 'padded', 'overflow', 'duplicate',
                                 'missing_second', 'stale_second', 'racing_search'])
def test_missing_source_requires_consistent_optional_selection_metadata(env, journey, monkeypatch, gmail, code, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    original_select, original_uid = wire.select, wire.uid
    selections = 0

    def select(folder, readonly=False):
        nonlocal selections
        status, count = original_select(folder, readonly=readonly)
        if wire.folder != 'All':
            return status, count
        selections += 1
        if selections == 2 and case in ('missing_second', 'stale_second'):
            if case == 'missing_second':
                wire.untagged_responses.pop(code)
            return status, count
        overflow = b'4294967296' if code == 'UIDNEXT' else b'9223372036854775808'
        values = {'zero': [b'0'], 'padded': [b'0100'], 'overflow': [overflow], 'duplicate': [b'100', b'100']}
        wire.untagged_responses[code] = values.get(case, [b'101' if case == 'changed' and selections == 2 else b'100'])
        return status, count

    def inventory(command, *args):
        result = original_uid(command, *args)
        if case == 'racing_search' and command == 'SEARCH' and selections == 2:
            wire.untagged_responses[code].append(b'101')
        return result

    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', inventory)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert selections == 2
    if case == 'stable':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize('gmail', [False, True])
def test_missing_source_refuses_uidnext_below_candidate(env, journey, monkeypatch, gmail):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    uid = wire.add(b'Message-ID: <another@example.test>\r\n\r\n', 'All')
    original_select, original_uid = wire.select, wire.uid

    def select(folder, readonly=False):
        status, count = original_select(folder, readonly=readonly)
        wire.untagged_responses['UIDNEXT'] = [uid.encode()]
        return status, count

    def inventory(command, *args):
        if command == 'SEARCH':
            return 'OK', [uid.encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', inventory)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('case', ['uidnext_below_count', 'nomodseq_conflict'])
def test_missing_source_requires_consistent_selection_metadata(env, journey, monkeypatch, gmail, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    if case == 'uidnext_below_count':
        wire.add(b'Message-ID: <another@example.test>\r\n\r\n', 'All')
    original_select, original_uid = wire.select, wire.uid

    def select(folder, readonly=False):
        status, count = original_select(folder, readonly=readonly)
        if case == 'uidnext_below_count':
            wire.untagged_responses['UIDNEXT'] = [b'1']
        else:
            wire.untagged_responses['HIGHESTMODSEQ'] = [b'100']
            wire.untagged_responses['NOMODSEQ'] = [b'']
        return status, count

    def inventory(command, *args):
        if command == 'SEARCH':
            return 'OK', [b'']
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', inventory)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('extra', ['before', 'after', 'nil', 'stale'])
def test_missing_source_refuses_ambiguous_fetch_literals(env, journey, monkeypatch, gmail, extra):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    original_fetch = wire.fetched

    if extra == 'stale':
        original_uid = wire.uid

        def delayed_fetch(command, *args):
            if command == 'FETCH' and 'FETCH' in wire.untagged_responses:
                return 'OK', wire.untagged_responses.pop('FETCH')
            status, data = original_uid(command, *args)
            if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
                uid = data[0].decode()
                (metadata, raw), closing = original_fetch(uid, wire.rows['All'][uid],
                    '(UID FLAGS RFC822.SIZE BODY.PEEK[] X-GM-MSGID X-GM-THRID X-GM-LABELS)')
                other = raw.replace(ROOT.encode(), b'<unrelated-mid@example.test>')
                assert other != raw and len(other) == len(raw)
                wire.untagged_responses['FETCH'] = [(metadata, other), closing]
            return status, data

        monkeypatch.setattr(wire, 'uid', delayed_fetch)

    def fetch(uid, value, items):
        (metadata, raw), closing = original_fetch(uid, value, items)
        before, body = metadata.split(b' BODY[] ')
        other = raw.replace(ROOT.encode(), b'<unrelated-mid@example.test>')
        assert other != raw and len(other) == len(raw)
        if extra == 'before':
            return [(before, other), (b'BODY[] ' + body, raw), closing]
        if extra == 'after':
            return [(metadata, other), (b'', raw), closing]
        # A parser can return [None] for no FETCH response, but cannot put
        # None beside a real response. Exercise explicit NIL on the wire.
        return [b"1 (BODY[] NIL)", (metadata, other), closing]

    if extra != 'stale':
        monkeypatch.setattr(wire, 'fetched', fetch)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('case', ['out_of_range', 'duplicate', 'reversed', 'unsolicited_out_of_range',
                                 'unsolicited_conflict', 'clean'])
def test_missing_source_requires_consistent_fetch_sequence(env, journey, monkeypatch, gmail, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    for mid in MATCHING_IDS:
        wire.add(f'Message-ID: {mid}\r\n\r\n'.encode(), 'All')
    original_uid, original_fetch = wire.uid, wire.fetched

    def candidate(command, *args):
        if command == 'SEARCH' and (args[1] == 'HEADER' or str(args[1]).startswith('(OR')):
            return 'OK', [' '.join(wire.rows[wire.folder]).encode()]
        return original_uid(command, *args)

    def fetch(uid, value, items):
        (metadata, raw), closing = original_fetch(uid, value, items)
        sequence, fields = metadata.split(b' ', 1)
        if case == 'out_of_range':
            sequence = b'3'
        elif case == 'duplicate':
            sequence = b'1'
        elif case == 'reversed':
            sequence = str(3 - int(sequence)).encode()
        extra = []
        if case == 'unsolicited_out_of_range':
            extra = [b'3 (FLAGS (\\Seen))']
        elif case == 'unsolicited_conflict':
            other_uid = next(item for item in wire.rows['All'] if item != uid)
            extra = [sequence + b' (UID ' + other_uid.encode() + b' FLAGS (\\Seen))']
        return [*extra, (sequence + b' ' + fields, raw), closing]

    monkeypatch.setattr(wire, 'uid', candidate)
    monkeypatch.setattr(wire, 'fetched', fetch)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if case == 'clean':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail,attribute', [(False, b'UID'), (False, b'RFC822.SIZE'),
    (True, b'UID'), (True, b'RFC822.SIZE'), (True, b'X-GM-MSGID'), (True, b'X-GM-THRID')])
@pytest.mark.parametrize('form', ['quoted', 'literal'])
def test_missing_source_requires_bare_numeric_fetch_metadata(env, journey, monkeypatch, gmail, attribute, form):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    original = wire.fetched

    def fetch(uid, value, items):
        (text, raw), closing = original(uid, value, items)
        number = re.search(rb'(?<=[ (])' + re.escape(attribute) + rb' ([0-9]+)', text)
        if number is None:
            return [(text, raw), closing]
        other = raw.replace(ROOT.encode(), b'<unrelated-mid@example.test>')
        assert len(other) == len(raw) and other != raw
        start, end = number.span(1)
        if form == 'quoted':
            return [(text[:start] + b'"' + number[1] + b'"' + text[end:], other), closing]
        marker = b'{' + str(len(number[1])).encode() + b'}'
        return [(text[:start] + marker, number[1]), (text[end:], other), closing]

    monkeypatch.setattr(wire, 'fetched', fetch)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert 'error' in response, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('bad_mid', ['<bad..id@example.test>', '<bad,id@example.test>', '<ümlaut@example.test>'])
def test_missing_source_refuses_invalid_archive_message_id(env, journey, monkeypatch, bad_mid):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    valid_mid = '<another-inbound@example.test>'
    source_id = journey.mail.add(valid_mid, 'customer@example.test', OWNER, reply=ROOT,
                                date='Thu, 08 Oct 2026 12:00:00 +0000')
    for folder in journey.mail.messages.values():
        for uid, raw in list(folder.items()):
            if valid_mid.encode() in raw:
                del folder[uid]
    with db.get_session() as session:
        session.query(Email).filter(Email.id == source_id).update({'message_id_header': bad_mid})
    response = scheduled_rpc(journey, source_email_id=source_id, missing_source_hold_version=1)
    assert 'error' in response, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize(('cleanup', 'opted_in'), [('all_failed', True), ('logout_refused', True),
    ('scope_cleanup_failed', True), ('bye_missing', True), ('bye_nil', True), ('bye_empty', True),
    ('bye_multiple', True), ('bye_stale', True), ('logout_exists_changed', True),
    ('logout_validity_changed', True), ('logout_expunge', True), ('logout_exists_changed', False),
    ('logout_uidnext_changed', True), ('logout_highestmodseq_changed', True),
    ('clean', True), ('all_failed', False),
    ('bye_missing', False), ('clean', False)])
def test_missing_source_requires_actual_client_cleanup(env, journey, monkeypatch, cleanup, opted_in):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    closed = []

    class Socket:
        def settimeout(self, timeout):
            pass

        def shutdown(self, how):
            closed.append('socket shutdown')

        def close(self):
            closed.append('socket close')
            if cleanup == 'all_failed':
                raise OSError('fixture socket close failure')

    def logout():
        closed.append('logout')
        if cleanup == 'all_failed':
            raise OSError('fixture logout failure')
        data = {'bye_missing': [], 'bye_nil': [None], 'bye_empty': [b''],
                'bye_multiple': [b'One response', b'Another response']}.get(cleanup, [b'Fixture response'])
        if cleanup == 'bye_stale':
            data = mailbox.wire.untagged_responses.pop('BYE')
        if cleanup == 'logout_exists_changed':
            mailbox.wire.untagged_responses['EXISTS'].append(b'1')
        elif cleanup == 'logout_validity_changed':
            mailbox.wire.untagged_responses['UIDVALIDITY'] = [b'99']
        elif cleanup == 'logout_expunge':
            mailbox.wire.untagged_responses['EXPUNGE'] = [b'1']
        elif cleanup in ('logout_uidnext_changed', 'logout_highestmodseq_changed'):
            code = cleanup.split('_')[1].upper()
            mailbox.wire.untagged_responses[code] = [b'101']
        return ('NO' if cleanup == 'logout_refused' else 'BYE'), data

    mailbox.wire.logout = logout

    if cleanup in ('logout_uidnext_changed', 'logout_highestmodseq_changed'):
        original_select = mailbox.wire.select

        def select(folder, readonly=False):
            result = original_select(folder, readonly=readonly)
            mailbox.wire.untagged_responses[cleanup.split('_')[1].upper()] = [b'100']
            return result

        monkeypatch.setattr(mailbox.wire, 'select', select)

    if cleanup == 'bye_stale':
        original_uid = mailbox.wire.uid

        def delayed_bye(command, *args):
            result = original_uid(command, *args)
            if command == 'SEARCH':
                mailbox.wire.untagged_responses['BYE'] = [b'Connection already closed']
            return result

        monkeypatch.setattr(mailbox.wire, 'uid', delayed_bye)

    def configure(client, protocol):
        open_connection, shutdown = protocol.open, protocol.shutdown

        def open_with_socket(self, *args, **kwargs):
            open_connection(self, *args, **kwargs)
            self.sock = Socket()

        def close_connection(self):
            closed.append('shutdown')
            if cleanup == 'all_failed':
                raise OSError('fixture shutdown failure')
            self.sock.close()
            shutdown(self)

        protocol.open = open_with_socket
        protocol.shutdown = close_connection
        if cleanup == 'scope_cleanup_failed':
            check = client._deadline_check

            def fail_cleanup_check():
                if 'logout' in closed and client._conn is None:
                    raise OSError('fixture cleanup deadline check failure')
                check()

            client._deadline_check = fail_cleanup_check

    def open_provider(owner, *, deadline=None):
        from zylch.email import mailboxes
        from tests.email.imap_source_wire import parser_provider

        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        return parser_provider(mailbox.wire, owner, hosts["imap_host"] or box.imap_host,
                               hosts["imap_port"] or box.imap_port, box.id, monkeypatch, configure=configure)

    monkeypatch.setattr('zylch.email.imap_mailbox.IMAPMailbox', open_provider)
    response = scheduled_rpc(journey, **({'missing_source_hold_version': 1} if opted_in else {}))
    if cleanup == 'bye_stale':
        assert 'logout' not in closed and 'socket shutdown' in closed, closed
    else:
        assert closed == ['logout', 'shutdown', 'socket close'], closed
    if not opted_in:
        assert response.get('error') == {'code': -32030,
            'message': 'MailboxProviderError: imap_source_inventory_incomplete'}, response
    elif cleanup == 'clean':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert 'error' in response, response
    assert not journey.calls and not mailbox.wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('boundary,code', [
    ('list_first', 'NO'), ('list_second', 'NO'), ('select_first', 'NO'),
    ('select_second', 'NO'), ('search_first', 'NO'), ('search_second', 'NO'),
    ('fetch', 'NO'), ('logout', 'NO'), ('search_first', 'BAD'),
    ('select_first', 'UIDNOTSTICKY'), ('select_second', 'UIDNOTSTICKY'),
    ('list_second', 'EXISTS'), ('search_first', 'UNAVAILABLE'), ('logout', 'BYE_CODE'),
    ('logout', 'BYE'), ('clean', None),
])
@pytest.mark.parametrize('opted_in', [True, False])
def test_missing_source_refuses_negative_provider_observation(env, journey, monkeypatch, gmail, boundary, code, opted_in):
    from zylch.email import mailboxes

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    if boundary != 'clean':
        wire.add(mailbox.original, 'All')
    candidate = wire.add(b'Message-ID: <another@example.test>\r\n\r\n', 'All') if boundary == 'fetch' else None
    original_list, original_select, original_uid = wire.list, wire.select, wire.uid
    lists = selections = searches = 0
    observed = []

    def report(where):
        if boundary != where:
            return
        observed.append(where)
        if code == 'EXISTS':
            wire.untagged_responses[code].append(b'2')
        elif code != 'BYE_CODE':
            wire.untagged_responses[code] = [b'[UNAVAILABLE] Incomplete fixture inventory' if code == 'NO' else b'']

    def listing():
        nonlocal lists
        lists += 1
        report('list_first' if lists == 1 else 'list_second')
        return original_list()

    def select(folder, readonly=False):
        nonlocal selections
        # Like imaplib EXAMINE, this discards the previous response buffer.
        wire.untagged_responses.clear()
        result = original_select(folder, readonly=readonly)
        selections += 1
        report('select_first' if selections == 1 else 'select_second')
        return result

    def uid(command, *args):
        nonlocal searches
        # imaplib clears these command-local responses before every command.
        for key in ('OK', 'NO', 'BAD'):
            wire.untagged_responses.pop(key, None)
        if command == 'SEARCH':
            searches += 1
            report('search_first' if searches == 1 else 'search_second')
            return 'OK', [candidate.encode() if candidate else b'']
        result = original_uid(command, *args)
        report('fetch')
        return result

    def logout():
        report('logout')
        return 'BYE', [b'[UNAVAILABLE] Incomplete fixture inventory' if code == 'BYE_CODE' else b'Fixture logout completed']

    monkeypatch.setattr(wire, 'list', listing)
    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', uid)
    wire.logout = logout

    def open_provider(owner, *, deadline=None):
        from zylch.email import mailboxes
        from tests.email.imap_source_wire import parser_provider

        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        return parser_provider(wire, owner, hosts["imap_host"] or box.imap_host,
                               hosts["imap_port"] or box.imap_port, box.id, monkeypatch)

    monkeypatch.setattr('zylch.email.imap_mailbox.IMAPMailbox', open_provider)
    response = scheduled_rpc(journey, **({'missing_source_hold_version': 1} if opted_in else {}))
    assert observed == ([] if boundary == 'clean' else [boundary]), (observed, response)
    if boundary == 'clean' and opted_in:
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert response.get('error', {}).get('code') == -32030, response
        if not opted_in:
            assert response['error']['message'] == 'MailboxProviderError: imap_source_inventory_incomplete', response
    assert len(wire.rows['All']) == (0 if boundary == 'clean' else 2 if candidate else 1)
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('headers,valid', [
    (b'References: <other@example.test>\r\nReferences: ' + ROOT.encode(), False),
    (b'In-Reply-To: <incomplete', False),
    (b'From: first@example.test\r\nFrom: second@example.test', False),
    (b'In-Reply-To: <other@example.test>\r\nIn-Reply-To: <different@example.test>', False),
    (b'References: <other@example.test> trailing', False),
    (b'References: <bad..id@example.test>', False),
    (b'In-Reply-To:', False),
    (b'References: <other@example.test>\r\n <different@example.test>\r\nIn-Reply-To: <different@example.test>', True),
    (b'References: <other@example.test><different@example.test>', True),
])
def test_missing_source_requires_unambiguous_candidate_headers(env, journey, monkeypatch, gmail, headers, valid):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    candidate = wire.add(f'Message-ID: {MATCHING_IDS[0]}\r\n'.encode() + headers + b'\r\n\r\nFixture\r\n', 'All')
    original_uid = wire.uid

    def uid(command, *args):
        if command == 'SEARCH':
            return 'OK', [candidate.encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'uid', uid)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if valid:
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('metadata,valid', [
    ({'RECENT': [b'2']}, False),
    ({'UNSEEN': [b'2']}, False),
    ({'RECENT': [b'1', b'0']}, False),
    ({'NOMODSEQ': [b'contradictory metadata']}, False),
    ({'RECENT': [b'-1']}, False),
    ({'RECENT': [b'01']}, False),
    ({'UNSEEN': [b'0']}, False),
    ({'UNSEEN': [b'1', b'1']}, False),
    ({'READ-ONLY': [b'unexpected']}, False),
    ({'FLAGS': [b'(\\Seen', b'\\Draft)']}, False),
    ({'FLAGS': [b'(\\Seen \\Seen)']}, False),
    ({'FLAGS': [b'(\\Seen)'], 'PERMANENTFLAGS': [b'(\\Draft)']}, False),
    ({'PERMANENTFLAGS': [b'(\\Seen)']}, False),
    ({'OK': [b'[UIDNEXT 100] Fixture'], 'UIDNEXT': [b'101']}, False),
    ({'OK': [b'[UNKNOWN2] Fixture']}, False),
    ({'OK': [b'[UIDNEXT] Fixture']}, False),
    ({'OK': [b'Fixture\r\nUnexpected response']}, False),
    ({'UNKNOWN': [b'1']}, False),
    ({'RECENT': [b'0'], 'UNSEEN': [b'1'], 'FLAGS': [b'(\\Seen \\Draft)'],
      'PERMANENTFLAGS': [b'(\\Seen \\*)'], 'READ-ONLY': [b''],
      'UIDNEXT': [b'100'], 'OK': [b'[UIDNEXT 100] Fixture', b'[READ-ONLY] Fixture']}, True),
    ({'NOMODSEQ': [b''], 'OK': [b'[NOMODSEQ] Fixture']}, True),
])
def test_missing_source_requires_recognized_selection_values(env, journey, monkeypatch, gmail, metadata, valid):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    wire.add(b'Message-ID: <unrelated@example.test>\r\n\r\n' if valid else mailbox.original, 'All')
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    original_select, original_uid = wire.select, wire.uid

    def select(folder, readonly=False):
        wire.untagged_responses.clear()
        selected = original_select(folder, readonly=readonly)
        wire.untagged_responses.update({key: values.copy() for key, values in metadata.items()})
        return selected

    def uid(command, *args):
        if command == 'SEARCH':
            return 'OK', [b'']
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', uid)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if valid:
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert len(wire.rows['All']) == 1
        assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('boundary', ['second_selection', 'search', 'fetch', 'logout'])
def test_missing_source_refuses_changed_selection_values(env, journey, monkeypatch, gmail, boundary):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    wire.add(mailbox.original, 'All')
    candidate = wire.add(b'Message-ID: <unrelated@example.test>\r\n\r\n', 'All')
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    original_select, original_uid = wire.select, wire.uid
    selections = 0

    def select(folder, readonly=False):
        nonlocal selections
        wire.untagged_responses.clear()
        selected = original_select(folder, readonly=readonly)
        selections += 1
        wire.untagged_responses['RECENT'] = [b'1' if boundary == 'second_selection' and selections == 2 else b'0']
        return selected

    def uid(command, *args):
        if command == 'SEARCH':
            if boundary == 'search':
                wire.untagged_responses['RECENT'] = [b'1']
            return 'OK', [candidate.encode()]
        if boundary == 'fetch':
            wire.untagged_responses['RECENT'] = [b'1']
        return original_uid(command, *args)

    def logout():
        if boundary == 'logout':
            wire.untagged_responses['RECENT'] = [b'1']
        return 'BYE', [b'Fixture logout completed']

    monkeypatch.setattr(wire, 'select', select)
    monkeypatch.setattr(wire, 'uid', uid)
    monkeypatch.setattr(wire, 'logout', logout, raising=False)

    def open_provider(owner, *, deadline=None):
        from zylch.email import mailboxes
        from tests.email.imap_source_wire import parser_provider

        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        return parser_provider(wire, owner, hosts["imap_host"] or box.imap_host,
                               hosts["imap_port"] or box.imap_port, box.id, monkeypatch)

    monkeypatch.setattr('zylch.email.imap_mailbox.IMAPMailbox', open_provider)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert len(wire.rows['All']) == 2
    assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('refs,reply', [
    (ROOT + ' ' + ROOT, ''),
    ('<unrelated@example.test> ' + ROOT, ''),
    ('', ROOT + ' <other-target@example.test>'),
    (ROOT, '<other-target@example.test>'),
])
def test_missing_source_refuses_contradictory_candidate_ancestry(env, journey, monkeypatch, gmail, refs, reply):
    from zylch.services.task_assignment_mail import Ancestry
    from zylch.services.task_assignment_types import AssignmentError

    mid = '<unrelated@example.test>'
    with pytest.raises(AssignmentError, match='Conflicting RFC'):
        Ancestry(ROOT).lineage({'message_id_header': mid, 'references': refs, 'in_reply_to': reply})
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    wire.add(mailbox.original, 'All')
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    headers = [f'Message-ID: {mid}']
    if refs:
        headers.append(f'References: {refs}')
    if reply:
        headers.append(f'In-Reply-To: {reply}')
    candidate = wire.add(('\r\n'.join(headers) + '\r\n\r\nFixture\r\n').encode(), 'All')
    original_uid = wire.uid

    def uid(command, *args):
        if command == 'SEARCH':
            return 'OK', [candidate.encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'uid', uid)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    assert len(wire.rows['All']) == 2
    assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('gmail', [False, True])
@pytest.mark.parametrize('case', ['cycle', 'inconsistent_chain', 'duplicate_id', 'clean'])
def test_missing_source_requires_consistent_candidate_graph(env, journey, monkeypatch, gmail, case):
    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    wire = mailbox.wire
    if case != 'clean':
        wire.add(mailbox.original, 'All')
    if not gmail:
        wire.capabilities = (b'UIDPLUS', b'MOVE')
    one, two = MATCHING_IDS
    first_refs = two if case == 'cycle' else '<first-root@example.test>'
    second_refs = '<different-root@example.test> ' + one if case == 'inconsistent_chain' else first_refs + ' ' + one
    if case == 'cycle':
        second_refs = one
    candidates = [wire.add(f'Message-ID: {mid}\r\nReferences: {refs}\r\n\r\n'.encode(), 'All')
                  for mid, refs in ((one, first_refs), (one if case == 'duplicate_id' else two, second_refs))]
    original_uid = wire.uid

    def uid(command, *args):
        if command == 'SEARCH':
            return 'OK', [' '.join(candidates).encode()]
        return original_uid(command, *args)

    monkeypatch.setattr(wire, 'uid', uid)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if case == 'clean':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert len(wire.rows['All']) == 3
        assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not wire.appends


@pytest.mark.parametrize('boundary', ['LIST', 'EXAMINE', 'UID SEARCH', 'UID FETCH', 'clean'])
def test_missing_source_recognizes_actual_tagged_completion(env, journey, monkeypatch, boundary):
    import imaplib
    from io import BytesIO
    from zylch.email import mailboxes

    publish_instructions(env)
    mailbox = source_wire(journey, monkeypatch)
    mailbox.remove()
    if boundary != 'clean':
        mailbox.wire.add(mailbox.original, 'All')
    candidate = f'Message-ID: {MATCHING_IDS[0]}\r\n\r\n'.encode()
    candidate_uid = mailbox.wire.add(candidate, 'All').encode()
    reached = []

    class ProtocolWire(imaplib.IMAP4):
        def open(self, host, port, timeout=None):
            self.input = BytesIO(b'* OK Fixture ready\r\n')

        def readline(self):
            return self.input.readline()

        def read(self, size):
            return self.input.read(size)

        def shutdown(self):
            self.input.close()

        def send(self, raw):
            tag, command = raw.rstrip(b'\r\n').split(b' ', 1)
            verb = b' '.join(command.split()[:2]) if command.startswith(b'UID ') else command.split()[0]
            completion = b'Fixture completed'
            if verb == b'CAPABILITY':
                responses = b'* CAPABILITY IMAP4rev1 X-GM-EXT-1\r\n'
            elif verb == b'LOGIN':
                responses = b''
            elif verb == b'LIST':
                responses = b'* LIST (\\All) "/" "All"\r\n'
            elif verb == b'EXAMINE':
                count = str(len(mailbox.wire.rows['All'])).encode()
                responses = (b'* FLAGS (\\Seen)\r\n* ' + count + b' EXISTS\r\n* 0 RECENT\r\n'
                             b'* OK [UIDVALIDITY 10] Fixture validity\r\n'
                             b'* OK [UIDNEXT 100] Fixture next UID\r\n'
                             b'* OK [PERMANENTFLAGS ()] Fixture flags\r\n')
                completion = b'[READ-ONLY] Fixture examined'
            elif verb == b'UID SEARCH':
                responses = b'* SEARCH ' + candidate_uid + b'\r\n'
            elif verb == b'UID FETCH':
                sequence = str(len(mailbox.wire.rows['All'])).encode()
                responses = (b'* ' + sequence + b' FETCH (UID ' + candidate_uid + b' FLAGS () RFC822.SIZE '
                             + str(len(candidate)).encode() + b' X-GM-MSGID 100 X-GM-THRID 200 X-GM-LABELS ()'
                             b' BODY[] {' + str(len(candidate)).encode() + b'}\r\n' + candidate + b')\r\n')
            else:
                assert verb == b'LOGOUT', command
                responses = b'* BYE Fixture logout completed\r\n'
            if verb.decode() == boundary:
                reached.append(boundary)
                completion = b'[UNKNOWN2] Fixture unrecognized status'
            self.input = BytesIO(responses + tag + b' OK ' + completion + b'\r\n')

    def open_provider(owner, *, deadline=None):
        box = mailboxes.primary(owner)
        hosts = mailboxes.env_hosts()
        client = IMAPClient(owner, 'fixture-only', imap_host=hosts['imap_host'] or box.imap_host,
                            imap_port=hosts['imap_port'] or box.imap_port,
                            smtp_host='smtp.example.test', smtp_port=587)
        monkeypatch.setattr(imaplib, "IMAP4_SSL", ProtocolWire)
        return RealMailbox(owner, client=client, mailbox_id=box.id)

    monkeypatch.setattr('zylch.email.imap_mailbox.IMAPMailbox', open_provider)
    response = scheduled_rpc(journey, missing_source_hold_version=1)
    if boundary == 'clean':
        assert response.get('result', {}).get('state') == 'mailbox_source_missing', response
    else:
        assert reached and len(mailbox.wire.rows['All']) == 2
        assert response.get('error', {}).get('code') == -32030, response
    assert not journey.calls and not mailbox.wire.appends

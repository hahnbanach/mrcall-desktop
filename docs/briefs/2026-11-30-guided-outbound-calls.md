# Guided outbound calls from MrCall Desktop

An authorized Desktop operator chooses a calling assistant and an international
destination. For a guided call the operator supplies what the caller should say,
the result to seek and the condition for ending the conversation. The caller's
actual voice session receives that assignment. The system sets a finite duration
at call creation and enforces it independently of model cooperation and the
Desktop client's lifetime.

Extend Desktop's approval-gated initiate_call path and the telephony it already
uses. Keep existing saved-configuration calls compatible. Bind each assignment
to one outbound call. Parallel calls, inbound calls and later calls must never
inherit it. The guided route must refuse unsupported configurations before
dialling. Preserve caller authorization, destination checks and uncertain-submit
semantics. Keep credentials, raw transcripts and private customer data out of
versioned artifacts.

Acceptance includes a real call through Desktop to a currently verified,
team-controlled voice assistant. Correlate a distinctive requested utterance,
a relevant response, a follow-up and actual terminal carrier evidence. Exercise
normal goal-based closure and demonstrate the independent cutoff for a continuing
conversation. Keep test calls short. Record redacted observations and the scope
of verification. A submission receipt alone cannot satisfy acceptance.

Assume a supported team-controlled carrier and voice configuration can be used
for the first guided-call path. No autonomous campaign or change to unrelated
business configuration is required.

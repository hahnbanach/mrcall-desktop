# Outbound calls through MrCall

<!-- doc-scope:start -->
Scope: Desktop's outbound call submission contract, authentication, approval and result limits.
<!-- doc-scope:end -->

`initiate_call` is registered for chat independently of the disabled legacy StarChat client. At execution it creates a StarChat client from the current in-memory Firebase session and closes that client afterward. It is in the canonical `APPROVAL_TOOLS` set: no approval callback or a declined approval means no call. Read-only `cs ask` does not grant it. An interactive authorized operator can use `cs chat --allow initiate_call` for a concrete call.

Every request needs `phone_number` in international format and an explicit `business_id` naming the **calling** assistant. The destination's assistant is not the caller. Session selection is not substituted at execution because it can change while approval is pending.

With only these two arguments, the tool places an ordinary call using the saved assistant configuration. Its request matches the dashboard.

```text
POST /mrcall/v1/{realm}/atom/{business_id}/outbound
auth: <current Firebase token>
Content-Type: application/json

{"toNumber": "390289040671"}
```

Formatting separators and an initial plus are removed; national leading zeros are retained. Malformed input, leading-zero national input and the dashboard's blocked Italian destination prefixes are refused before HTTP. The caller must supply the country code; digit syntax alone cannot distinguish every national number from an international one. The client rejects arbitrary variable, contact and caller ID overrides.

For a guided call, supply all four additional tool arguments.

| Argument | Meaning |
| --- | --- |
| `instructions` | What the caller should say for this assignment. |
| `objective` | What the conversation should accomplish. |
| `end_condition` | When the caller should say goodbye and hang up. |
| `max_duration_seconds` | Integer duration limit between 1 and 600 seconds. |

Each text value must contain non-whitespace text and fit within 1,200 characters.
The approval preview includes the caller, destination and all four fields.
Guided requests use `POST /mrcall/v1/{realm}/atom/{business_id}/guided_outbound`
with the fields `toNumber`, `instructions`, `objective`, `endCondition`
and `maxDurationSeconds`. A guided request requires a StarChat deployment that
supports this endpoint. Desktop sends it once. Missing call or conversation
identifiers, a server failure, or an explicit uncertain receipt leave the guided outcome unknown. Desktop preserves identifiers from an uncertain receipt for reconciliation.

For a known pre-dispatch setup failure, chat displays that no request reached
the carrier and returns `failed/submission_setup_failed`. A definite carrier
refusal returns `rejected/carrier_rejected`. The client uses fixed messages
for those status and reason pairs. An unrecognized provider error receives
the generic failure message. An uncertain submission carries `status=unknown`
and any available carrier identifiers. None of these results triggers a retry.

A successful HTTP response with the expected receipt yields `status=submitted`, HTTP status and the provider response. It does not establish connection, audio quality, conversation completion or customer-line forwarding. No fabricated call ID is returned. Transport failures report an unknown outcome and prohibit automatic retry because the call may already have started. HTTP or explicit provider failures are not reported as success.

Verify guided calls by correlating the provider identifiers with the conversation and the terminal carrier record. The submission tool returns its receipt only.

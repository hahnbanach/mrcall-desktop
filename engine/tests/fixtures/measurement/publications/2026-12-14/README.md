# December 14 CHAT publication evidence

The two ZIP files are GitHub's original synthetic CHAT case reports.
The [manifest](runs.json) binds their SHA-256 digests, workflow commits,
fixture, artifact IDs and protected ledger runs. No account data or
model answer text is needed for this proof.

Publication `58b538fd` combines the ten scored reference cases from
49268054216 with the single missing case from 49270715859. The first
report records a candidate exception on chat-09. It contains neither an
answer nor the exception type. It does not record a numeric benchmark.
The preceding protected reference and both older scored checkpoints use
the same index score as the recovery's live input. The second report
also covers all eleven independent Sonnet cases.

From a full checkout with the protected data branch fetched, run
`python scripts/measurement_provenance.py` in the engine directory.
The verifier checks both case sets, original failure, current scores,
semantic assessment identities, request hashes, charges, cumulative
admission and the native remeasurement decision.

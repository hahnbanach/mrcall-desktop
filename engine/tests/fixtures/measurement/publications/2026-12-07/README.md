# December 7 publication receipts

The five ZIP files are GitHub's original, digest-verified `chat-case-outcomes`
artifacts. They contain allow-listed synthetic outcomes and charges. The
manifest identifies the workflow run, source fixture revision, ledger run and
archive digest for each attempt. The protected data history retains earlier
case revisions and the original reservation and settlement for every charge.

The offline provenance CLI authenticates the manifest and ZIPs, recomputes
the aggregate from matching cases and captured requests, then replays the
publication using the final workflow's reviewed fixture revision. Rows from
older revisions remain auditable in the protected first-parent history.

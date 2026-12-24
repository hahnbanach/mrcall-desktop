import type { StripeAPI } from './stripe'
import type { ChatSendOptions, ChatSendResult, QontoAPI } from './finance'
import type { MailboxDraftAPI } from './drafts'

export interface ZylchTask {
  id: string
  owner_id: string
  event_type: string
  event_id: string
  contact_email: string
  /**
   * Phone identifier populated for tasks whose trigger channel is
   * WhatsApp (whatsapp-pipeline-parity Fase 3a). Email/phone/calendar
   * tasks leave this NULL. The F8 dedup sweep clusters on
   * `contact_email OR contact_phone` so a cross-channel duplicate
   * collapses regardless of which channel surfaced first.
   */
  contact_phone?: string | null
  contact_name?: string
  /**
   * Short action-oriented title produced by the task detector
   * (TASK_DECISION_TOOL). Names the real subject/person, not the
   * email-sender envelope. NULL on tasks created before this field
   * existed — the UI falls back to contact_name / contact_email.
   */
  title?: string | null
  action_required: boolean
  urgency: 'high' | 'medium' | 'low' | string
  reason: string
  suggested_action: string
  created_at: string
  analyzed_at?: string
  completed_at?: string | null
  close_note?: string | null
  pinned?: boolean
  /**
   * Most recent dated event tied to this task: latest source email
   * date, calendar event start, etc. Falls back to `analyzed_at` →
   * `created_at` so the field is always populated. Engine-provided
   * (ISO 8601 UTC).
   */
  last_signal_at?: string | null
  /**
   * Semantic channel ('email' / 'phone' / 'calendar' / 'whatsapp'),
   * distinct from event_type. NULL on legacy rows that predate the
   * Fase 3.2 column — the renderer treats null as 'email' for the
   * filter so the dropdown stays consistent.
   */
  channel?: 'email' | 'phone' | 'calendar' | 'whatsapp' | string | null
  sources: {
    qonto?: { source_id: string; source_revision: string }
    emails: string[]
    /**
     * WhatsApp message PKs (UUIDs) attached to this task
     * (whatsapp-pipeline-parity Fase 3a). Optional — every task
     * created before Fase 3 ships, and every email/calendar task,
     * omits this field. Cross-channel tasks carry BOTH `emails` and
     * `whatsapp_messages` populated.
     */
    whatsapp_messages?: string[]
    blobs: string[]
    calendar_events: string[]
    /**
     * Channel-native conversation id: RFC 2822 thread cluster for
     * email, ``chat_jid`` for WhatsApp (``<digits>@s.whatsapp.net``
     * or ``<digits>@lid`` privacy-mode pseudonym). The Source panel
     * uses the suffix to pick the right rendering branch.
     */
    thread_id?: string | null
    /**
     * WhatsApp chat_jid pointer for cross-channel tasks
     * (whatsapp-pipeline-parity Fase 4). Stamped on the FIRST WA
     * touchpoint to the task — whether the task was email-derived
     * (gained a WA touchpoint via F7 cross-channel match) or
     * WA-derived. Renderer's Source-panel toggle reads this
     * alongside `thread_id` to pick which channel to render. NULL
     * on tasks with no WA touchpoint.
     */
    whatsapp_chat_jid?: string | null
  }
}

export interface ThreadEmail {
  id: string
  from_email: string
  from_name: string
  to_email: string
  cc_email: string
  date: string
  subject: string
  body_plain: string
  /**
   * Raw HTML body from the original email, or empty string if the message
   * had no HTML alternative. Rendered inside a fully-sandboxed iframe
   * (sandbox="") so scripts, forms, top-level navigation and plugin
   * content are all disabled. Empty → fall back to `body_plain`.
   */
  body_html: string
  is_auto_reply: boolean
  is_user_sent: boolean
  has_attachments: boolean
  attachment_filenames: string[]
  /** The mailbox this row was synced through (see `Mailbox`). */
  mailbox_id?: string | null
  /** Address of that mailbox — the reading pane's per-message chip. */
  mailbox_address?: string | null
  /**
   * PEC rows only: the wrapped original's Message-ID. The row's own
   * `id` is the provider's envelope; a reply threads on this one.
   */
  original_message_id?: string | null
  /** PEC rows only: the transport markers the envelope carried. */
  pec_markers?: {
    kind: 'transport' | 'receipt' | 'anomaly'
    receipt_type?: string | null
    reference_message_id?: string | null
    headers?: Record<string, string>
  } | null
}

export interface EmailThreadResult {
  emails: ThreadEmail[]
}

/** One of the profile's IMAP mailboxes as `mailboxes.list` returns it:
 *  never a password. The primary is the sign-up address configured in
 *  Settings (`EMAIL_*`) and is read-only through `mailboxes.*`. */
export interface Mailbox {
  id: string
  address: string
  imap_host: string | null
  imap_port: number | null
  smtp_host: string | null
  smtp_port: number | null
  preset: string | null
  is_primary: boolean
  /** Whether the mailbox can log in (address plus a stored password). */
  configured: boolean
  /** `ok` (last sync succeeded), `error` (`last_error` set) or `never`. */
  state: 'ok' | 'error' | 'never'
  last_sync_at: string | null
  last_error: string | null
  created_at: string | null
}

/** A provider preset from `mailboxes.presets`; `password_label` names the
 *  credential the provider expects (e.g. "PEC mailbox password"). */
export interface MailboxPreset {
  id: string
  label: string
  domains: string[]
  imap_host: string
  imap_port: number
  imap_security: 'ssl' | 'starttls'
  smtp_host: string | null
  smtp_port: number | null
  smtp_security: 'ssl' | 'starttls'
  username: 'full_address'
  password_label: string
}

/** Every `mailboxes.*` refusal is an answer, never a rejection. Statuses:
 *  test → ok | auth | unreachable | tls | folder | invalid; add adds
 *  duplicate | secret; update adds secret | unknown | primary; remove →
 *  ok | unknown | primary. */
export type MailboxStatus =
  | 'ok'
  | 'auth'
  | 'unreachable'
  | 'tls'
  | 'folder'
  | 'invalid'
  | 'duplicate'
  | 'secret'
  | 'unknown'
  | 'primary'

export interface MailboxTestResult {
  ok: boolean
  status: MailboxStatus
  message: string
}

export interface MailboxMutationResult {
  ok: boolean
  status: MailboxStatus
  message?: string
  mailbox?: Mailbox
}

/** Per-mailbox outcome of `emails.archive`; `error` names a login,
 *  connection or missing-message failure of that mailbox. */
export interface ArchiveMailboxResult {
  mailbox_id: string
  attempted: number
  moved: number
  error: string | null
}

export interface ArchiveResult {
  /** True only when every mailbox moved everything it held. */
  ok: boolean
  /** Rows stamped `archived_at`. */
  archived: number
  mailboxes: ArchiveMailboxResult[]
}

export interface InboxThread {
  thread_id: string
  subject: string
  from_email: string
  from_name: string
  to_email: string
  date: string
  snippet: string
  unread: boolean
  has_attachments: boolean
  pinned: boolean
  message_count: number
  last_email_id: string
  /** Mailboxes holding rows of this thread (a message delivered to two
   *  mailboxes is two rows in one thread). */
  mailbox_ids?: string[]
}

export interface WhatsAppThread {
  jid: string
  name: string | null
  phone: string | null
  is_group: boolean
  message_count: number
  last_at: string | null
  last_preview: string
  last_from_me: boolean
  /** Matching message text — present only on search results. */
  match_snippet?: string | null
}

export interface WhatsAppMessage {
  id: string
  message_id: string
  chat_jid: string
  sender_jid: string
  sender_name: string | null
  text: string | null
  media_type: string | null
  transcription: string | null
  is_from_me: boolean
  is_group: boolean
  timestamp: string | null
}

/**
 * Streaming event from the engine's task solve loop. Sent over the
 * `tasks.solve.event` JSON-RPC notification; mirrored from the engine
 * shape in `engine/zylch/services/task_executor.py` and the queue
 * envelope in `engine/zylch/rpc/methods.py:tasks_solve`.
 *
 * Every event carries `task_id` so the renderer can route to the right
 * conversation — with multiple solves potentially queued at once, the
 * old "implicit-attribution-to-active-conv" contract no longer holds.
 *
 * Lifecycle:
 *   queued    → emitted if the engine lock is held by another solve;
 *               renderer shows "In coda".
 *   starting  → lock acquired, model work begins.
 *   thinking / tool_use_start / tool_call_pending / tool_result → as before.
 *   done      → clean finish (incl. user-cancelled, with result.cancelled).
 *   error     → executor exception.
 */
type SolveEventBase = { task_id?: string }
export type SolveEvent = SolveEventBase &
  (
    | { type: 'queued' }
    | { type: 'starting' }
    | { type: 'thinking'; text: string }
    | {
        type: 'tool_use_start'
        tool_use_id: string
        name: string
      }
    | {
        type: 'tool_call_pending'
        tool_use_id: string
        name: string
        input: Record<string, unknown>
        preview: string
      }
    | {
        type: 'tool_result'
        tool_use_id: string
        name: string
        output: string
        approved: boolean
      }
    | {
        type: 'done'
        result: {
          messages?: unknown[]
          cancelled?: boolean
          task_missing?: boolean
          /**
           * Set by the engine when a mutating solve was followed by an
           * automatic `tasks.reanalyze`. ``action`` mirrors the
           * reanalyze decision (`kept` / `closed` / `updated` /
           * `skipped`); the renderer uses `closed` to flip the
           * conversation to read-only mode and refresh the Tasks tab.
           */
          auto_reanalyzed?: {
            action: 'kept' | 'closed' | 'updated' | 'skipped'
            reason?: string
            error?: string
          }
        }
      }
    | { type: 'error'; message: string }
  )

export interface PreparationStatus {
  paused: boolean
  running: boolean
  attempted: number
  completed: number
  failed: number
  limit: number
  next_run_limit: number
  pending: number
  checkpoints_completed: number
  suspended: number
  retry_waiting: number
  stop_reason: string
  stop_cause?: '' | 'person' | 'budget' | 'provider' | 'engine'
  stop_code?: string
  stopped_at?: number | null
  retry_at?: number
  analyze_since?: string | null
  left_out?: number
  failed_items: Array<{ stage: string; source: string; attempts: number; retry_at: number }>
}

export interface PreparationResult extends PreparationStatus {
  success: boolean
  summary: string
  errors: Array<{ stage: string; detail: string }>
}

export interface ZylchAPI {
  drafts: MailboxDraftAPI
  system: { capabilities: () => Promise<{ chat_history_binding?: number }> }
  stripe: StripeAPI
  qonto: QontoAPI
  preparation: {
    status: () => Promise<PreparationStatus>
    pause: () => Promise<PreparationStatus>
    unpause: (since?: string) => Promise<PreparationStatus>
    resume: () => Promise<PreparationResult>
    resetFailures: (stage: string, source: string) => Promise<{ reset: boolean }>
  }
  llm: { models: (provider?: string) => Promise<{ provider: string; models: { id: string; label: string; provider: string }[]; available: boolean; reason: string }> }
  usage: {
    reconcile: (cursor?: string) => Promise<{ recovered: number; unresolved: number; message: string; next_cursor: string | null }>
    today: () => Promise<{
      spent_usd: number
      budget_usd: number
      reserved_usd: number
      pricing_fault: boolean
      billing_supported: boolean
      billing_reason?: string
      model_policy?: { provider: string; preset: string; model: string | null; roles: Record<string, string | null>; paused?: Record<string, string>; quality_status: string; credential_configured: boolean }
      remaining_usd: number
      exceeded: boolean
      paused: boolean
      resets_at: string
      calls_today: number
      by_site: Record<string, { calls: number; est_usd: number }>
    }>
  }
  tasks: {
    list: (p?: { include_completed?: boolean; include_skipped?: boolean }) => Promise<ZylchTask[]>
    complete: (task_id: string, note?: string | null) => Promise<{ ok: boolean }>
    reopen: (task_id: string) => Promise<{ ok: boolean }>
    skip: (task_id: string) => Promise<{ ok: boolean }>
    pin: (task_id: string, pinned: boolean) => Promise<{ ok: boolean }>
    reanalyze: (task_id: string) => Promise<{
      ok: boolean
      action: 'kept' | 'closed' | 'updated'
      reason: string
      task_id: string
      usage?: Record<string, unknown>
    }>
    listByThread: (thread_id: string) => Promise<ZylchTask[]>
    /** Manual dedup sweep (Settings → Maintenance). Same worker as the
     *  automatic post-/update path. */
    dedupNow: () => Promise<{
      clusters_examined: number
      clusters_with_dups: number
      tasks_closed: number
      skipped_recently_reopened: number
      skipped_oversize: number
      no_llm: boolean
    }>
    /** Agentic solve — fires SOLVE_SYSTEM_PROMPT with the task's
     *  pre-built context. The live event stream arrives via the
     *  'tasks.solve.event' notification (see SolveEvent below); this
     *  promise resolves only after `done` or `error`. Single solve at
     *  a time engine-side (asyncio.Lock). */
    solve: (
      task_id: string,
      instructions?: string
    ) => Promise<{ ok: boolean; result?: unknown; error?: string }>
    solveApprove: (
      tool_use_id: string,
      payload: { approved: boolean; edited_input?: Record<string, unknown> | null }
    ) => Promise<{ ok: boolean }>
    solveCancel: (task_id?: string) => Promise<{
      ok: boolean
      task_id?: string
      cancelled_pending?: number
      error?: string
    }>
  }
  memory: {
    /** Manual memory reconsolidation (Settings → Maintenance). Walks
     *  user:<owner_id> blobs, groups by canonical Name, calls the
     *  LLM merge service per pair, deletes redundant duplicates. */
    reconsolidateNow: () => Promise<{
      ok: boolean
      error?: string
      groups_examined?: number
      blobs_examined?: number
      blobs_merged?: number
      blobs_kept_distinct?: number
      pair_cap_hit?: boolean
      no_llm?: boolean
      /** Another daemon on the same company store holds the sweep lock. */
      skipped?: boolean
      reason?: string
    }>
    /** Ensure this profile has a company memory key; returns it in clear
     *  (the show-once moment after account creation). */
    keyMint: () => Promise<{ key: string; minted: boolean }>
    /** Shape check only (22 URL-safe base64 chars, 128 bits). */
    keyValidate: (key: string) => Promise<{ well_formed: boolean; reason: string }>
    /** Whether memory is usable and why not; sizes when it is. Never a path. */
    status: () => Promise<{
      has_key: boolean
      available: boolean
      reason: string
      self_notion?: string | null
      blob_count?: number
      fact_count?: number
      contributors?: string[]
    }>
    /** The echo before a join: creates nothing; unknown key → exists=false. */
    joinPreview: (key: string) => Promise<{
      well_formed: boolean
      exists: boolean
      reason: string
      self_notion?: string | null
      blob_count?: number
      fact_count?: number
      contributors?: string[]
    }>
    /** Merge this profile's memory into the store the key names, write
     *  the key, rebind the running engine. The ONLY write path for
     *  MEMORY_KEY (settings.update refuses it). */
    join: (key: string) => Promise<{
      ok: boolean
      reason?: string
      already?: boolean
      merged?: Record<string, number>
      self_notion?: string | null
      blob_count?: number
      contributors?: string[]
    }>
  }
  chat: {
    send: (
      message: string,
      conversation_history?: unknown[],
      opts?: ChatSendOptions
    ) => Promise<ChatSendResult>
    approve: (
      tool_use_id: string,
      approvedOrOpts?:
        | boolean
        | { mode: 'once' | 'session' | 'deny'; edited_input?: Record<string, unknown> }
    ) => Promise<{ ok: boolean }>
  }
  update: {
    run: () => Promise<any>
  }
  sync: {
    /** Data-fetch only (IMAP email + WhatsApp). Skips memory extraction
     *  and task detection. Progress is streamed via the ``sync.progress``
     *  notification with ``{pct, message}``. The "Sync" card on the
     *  Update view drives this. */
    run: (params?: { days_back?: number }) => Promise<{
      success: boolean
      summary: string
      result: {
        sync_new: number
        wa_messages: number
        wa_contacts: number
        wa_skipped_reason?: string | null
      }
      errors: Array<{
        severity?: string
        title?: string
        detail?: string
        action?: string
        /** The mailbox address a per-mailbox sync failure belongs to. */
        mailbox?: string
      }>
    }>
  }
  setup: {
    /** Read-only snapshot used by the Update view to decide which of the
     *  three cards (Sync / Train / Update) is selectable.
     *  - ``has_synced``: ≥1 email or WhatsApp message in the local DB
     *    (gates the Train card).
     *  - ``has_trained``: ≥1 ``agent_prompts`` row exists (gates the
     *    Update card). */
    state: () => Promise<{
      has_synced: boolean
      has_trained: boolean
      emails_count: number
      whatsapp_messages_count: number
      agents_trained: string[]
      emails_analyzed_count?: number | null
      emails_pending_analysis?: number | null
      last_email_analyzed_at?: string | null
      /** Per active mailbox (additive); empty when the breakdown cannot be queried. */
      mailboxes?: Array<{
        mailbox_id: string
        address: string
        emails_count: number
        emails_pending_analysis: number
      }>
    }>
  }
  /** Redacted same-machine handoff; never contains descriptor credentials. */
  workspace: {
    status: () => Promise<
      | { available: true; uid: string; email: string; engineWsUrl: string; descriptorPath: string; command: string }
      | { available: false; reason: string }
    >
  }
  agents: {
    /** Runs the 3 personalised-agent trainers serially (memory_message —
     *  channel-aware over email + WhatsApp; task_email — task detection;
     *  emailer — writing style). Progress is streamed via the
     *  ``agents.train.progress`` notification with
     *  ``{pct, step, total, current, message}``. */
    trainAll: () => Promise<{
      ok: boolean
      error?: string
      results: Record<
        string,
        {
          ok: boolean
          error?: string
          threads_analyzed?: number
          whatsapp_chats_analyzed?: number
        }
      >
    }>
  }
  emails: {
    listByThread: (threadId: string) => Promise<EmailThreadResult>
    /** `mailbox_id` restricts the rows to one mailbox; absent, every
     *  active mailbox contributes. */
    listInbox: (params?: {
      limit?: number
      offset?: number
      mailbox_id?: string
    }) => Promise<{ threads: InboxThread[] }>
    listSent: (params?: {
      limit?: number
      offset?: number
      mailbox_id?: string
    }) => Promise<{ threads: InboxThread[] }>
    /**
     * Gmail-style thread search. ``query`` accepts the operators
     * documented in ``docs/ipc-contract.md`` (``from:``, ``to:``,
     * ``cc:``, ``subject:``, ``body:``, ``has:attachment``,
     * ``is:unread|read|pinned|auto``, ``before:`` / ``after:``,
     * ``older_than:Nd``, ``newer_than:Nd``, ``filename:``). Bare terms
     * match across subject/body/snippet/from. Returns the same
     * ``InboxThread`` shape as ``listInbox`` / ``listSent`` so the
     * thread list renders unchanged.
     */
    search: (params: {
      query: string
      folder?: 'inbox' | 'sent' | 'all'
      limit?: number
      offset?: number
      mailbox_id?: string
    }) => Promise<{ threads: InboxThread[] }>
    pin: (threadId: string, pinned: boolean) => Promise<{ ok: boolean; affected: number }>
    markRead: (threadId: string) => Promise<{ ok: boolean; affected: number }>
    /** IMAP MOVE per mailbox of the thread's rows, then the local flag on
     *  the rows whose copy moved. A failure is an answer (`ok: false`,
     *  per-mailbox `error`), never a rejection: the caller must read
     *  `ok` and roll back its optimistic removal. */
    archive: (threadId: string) => Promise<ArchiveResult>
    deleteLocal: (threadId: string) => Promise<{ ok: boolean; deleted: number }>
  }
  /** Additional IMAP mailboxes. The primary is read-only here (it is
   *  configured through the `EMAIL_*` settings); refusals are answers
   *  with a `status`, never rejections; no result carries a password. */
  mailboxes: {
    list: () => Promise<{ mailboxes: Mailbox[] }>
    presets: () => Promise<{ presets: MailboxPreset[] }>
    /** IMAP login plus read-only opens of INBOX, Sent and archive.
     *  Nothing is stored. */
    test: (params: {
      address: string
      password: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
    }) => Promise<MailboxTestResult>
    /** Runs the test first; refuses an active duplicate (`duplicate`). */
    add: (params: {
      address: string
      password: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
      preset?: string
    }) => Promise<MailboxMutationResult>
    /** Re-tests when a host, port or password changes; `primary` for the
     *  primary, `unknown` for an id without an active row. */
    update: (params: {
      mailbox_id: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
      password?: string
      preset?: string
    }) => Promise<MailboxMutationResult>
    /** Hides the mailbox (rows and memory kept); `primary` is refused. */
    remove: (mailboxId: string) => Promise<MailboxMutationResult>
  }
  files: {
    select: () => Promise<string[]>
    selectDirectories: () => Promise<string[]>
  }
  profile: {
    /** Resolves to the profile this window's sidecar is bound to.
     *  `id` is the on-disk directory name (Firebase UID — stable, safe
     *  as a key); `email` is the display label from the profile's
     *  `.env`, null when the file is missing or unreadable. */
    current: () => Promise<{ id: string; email: string | null }>
  }
  profiles: {
    /** Each entry is `{id, email}`. Render the email; key by id. */
    list: () => Promise<Array<{ id: string; email: string | null }>>
    create: (
      email: string,
      values: Record<string, string>
    ) => Promise<{ ok: boolean; profile: string }>
  }
  window: {
    /** Opens a fresh auth-pending window. `id` is the picked profile
     *  dir (Firebase UID); the dir's email is used as a SignIn pre-fill
     *  hint. Actual profile binding happens after Firebase signin. */
    openForProfile: (id: string) => Promise<{ ok: boolean }>
  }
  narration: {
    summarize: (lines: string[], context?: string) => Promise<{ text: string; paused?: string }>
    predict: (message: string, context?: string) => Promise<{ text: string; paused?: string }>
  }
  settings: {
    schema: () => Promise<{
      fields: Array<{
        key: string
        label: string
        type: 'text' | 'password' | 'number' | 'select' | 'textarea'
        group: string
        optional?: boolean
        options?: string[]
        help?: string
        secret?: boolean
      }>
    }>
    get: () => Promise<{ values: Record<string, string> }>
    /** One secret, in clear, by name — the counterpart to `get`'s mask.
     *  Used for the company memory key; the engine refuses a non-secret key. */
    getSecret: (key: string) => Promise<{ key: string; value: string }>
    update: (
      updates: Record<string, string>
    ) => Promise<{ ok: boolean; applied: string[]; skipped_unchanged: string[] }>
    /** Per-installation backend location (LOCAL stdio vs REMOTE
     *  WebSocket). Persisted machine-global in
     *  ~/.zylch/backend-config.json, NOT in the profile .env. Renderer-only
     *  IPC (no sidecar). */
    getBackendLocation: () => Promise<{ location: 'local' | 'remote'; url?: string }>
    setBackendLocation: (
      location: 'local' | 'remote',
      url?: string
    ) => Promise<{ ok: boolean }>
    /** Diagnostic: open a transient WS to `url` with the current Firebase
     *  token + probe identity via account.who_am_i. Reports the identity
     *  on success or the classified failure (401/403/refused/timeout). */
    testBackendConnection: (
      url: string
    ) => Promise<
      | { ok: true; signedIn: boolean; uid?: string; email?: string | null }
      | { ok: false; code: string; message: string }
    >
  }
  sidecar: {
    restart: () => Promise<{ ok: boolean }>
  }
  /** Vendor-side provisioning (B4). POSTs this window's bound profile's
   *  Settings values to provisiond so a vendor-hosted zylch-server@<uid>
   *  daemon can be reconciled up. Requires a Firebase ID token already
   *  pushed via account.pushToken. `code` is one of: 'not_signed_in',
   *  'no_profile', 'already_provisioned', 'session_expired',
   *  'bad_request', 'network_error', 'server_error', 'no_window'. */
  provision: {
    start: () => Promise<
      | { ok: true; uid: string; state: 'preparing' }
      | { ok: false; code: string; message: string }
    >
    /** Polls provisiond's status route for the signed-in uid. `state` is
     *  one of 'active' | 'preparing' | 'problem' | 'not_provisioned'. */
    status: () => Promise<
      | { ok: true; state: 'active' | 'preparing' | 'problem' | 'not_provisioned' }
      | { ok: false; code: string; message: string }
    >
  }
  account: {
    onTokenRefreshRequest: (handler: (uid: string) => Promise<boolean>) => () => void
    /** Out-of-band Firebase token push to the MAIN process (canonical
     *  Phase-2 path). Main caches it per window for the remote-WS
     *  handshake AND forwards it into a LOCAL engine via
     *  set_firebase_token. */
    pushToken: (args: {
      uid: string
      email: string | null
      idToken: string
      expiresAtMs: number
      /** Firebase REFRESH token — lets the engine refresh the ID token
       *  server-side for headless / remote operation (WS `auth.refresh`
       *  and the local `account.set_firebase_token` path). */
      refreshToken: string
    }) => Promise<{ ok: boolean }>
    /** Direct in-band push to the engine. Back-compat; prefer pushToken
     *  (which also covers the remote-WS handshake). */
    setFirebaseToken: (args: {
      uid: string
      email: string | null
      idToken: string
      expiresAtMs: number
    }) => Promise<{ ok: boolean }>
    signOut: () => Promise<{ ok: boolean }>
    whoAmI: () => Promise<{
      signed_in: boolean
      uid?: string
      email?: string | null
      expires_at_ms?: number
    }>
    /** Fetch the signed-in user's MrCall credit balance via the
     *  mrcall-agent proxy. Returns the server payload verbatim, OR
     *  `{error: 'auth_expired'}` when the cached Firebase ID token was
     *  rejected (renderer should refresh + retry). */
    balance: () => Promise<
      | {
          balance_credits: number
          balance_micro_usd: number
          balance_usd: number
          granularity_micro_usd?: number
          estimate_messages_remaining?: number
        }
      | { error: 'auth_expired' }
    >
  }
  sms: {
    /** Per-business SMS sender (SMS_FROM, <=11 chars) — the `from` used by
     *  /api/desktop/sms/send. Backed by mrcall-agent -> StarChat. */
    getSender: () => Promise<{ sender: string; business_id?: string } | { error: 'auth_expired' }>
    setSender: (
      sender: string
    ) => Promise<{ sender: string; business_id?: string } | { error: 'auth_expired' }>
  }
  mrcall: {
    listMyBusinesses: (params?: {
      offset?: number
      limit?: number
    }) => Promise<{ businesses: unknown[]; role: string }>
    searchBusinesses: (params?: {
      emailAddress?: string
      name?: string
      surname?: string
      companyName?: string
      nickname?: string
      businessPhoneNumber?: string
      vatId?: string
      businessId?: string
      address?: string
      countryAlpha2?: string
      subscriptionStatus?: string
      offset?: number
      limit?: number
    }) => Promise<{ businesses: unknown[]; role: string }>
  }
  google: {
    calendar: {
      connect: () => Promise<{ ok: boolean; email: string; scope: string }>
      disconnect: () => Promise<{ ok: boolean }>
      status: () => Promise<{
        connected: boolean
        signed_in?: boolean
        email?: string | null
      }>
      cancel: () => Promise<{ cancelled: boolean }>
    }
  }
  whatsapp: {
    connect: () => Promise<{
      ok: boolean
      phone?: string | null
      display_name?: string | null
      reason?: string
    }>
    disconnect: (
      forgetSession?: boolean
    ) => Promise<{ ok: boolean; forgot: boolean; error?: string }>
    status: () => Promise<{
      connected: boolean
      has_session: boolean
      phone?: string | null
      display_name?: string | null
    }>
    cancel: () => Promise<{ cancelled: boolean }>
    listThreads: (params?: {
      limit?: number
      offset?: number
    }) => Promise<{
      threads: WhatsAppThread[]
      total_messages?: number
      owner_id?: string
      breakdown_by_server?: Record<string, number>
      error?: string
    }>
    listMessages: (params: {
      chat_jid: string
      limit?: number
      offset?: number
    }) => Promise<{ messages: WhatsAppMessage[]; error?: string }>
    searchMessages: (params: {
      query: string
      limit?: number
    }) => Promise<{ threads: WhatsAppThread[]; query?: string; error?: string }>
    sendMessage: (params: {
      chat_jid: string
      text: string
    }) => Promise<{ ok: boolean; message?: WhatsAppMessage; error?: string }>
  }
  shell: {
    openExternal: (url: string) => Promise<{ ok: boolean }>
  }
  signin: {
    googleStart: () => Promise<{
      ok: boolean
      idToken?: string
      email?: string | null
      error?: string
    }>
    googleCancel: () => Promise<{ cancelled: boolean }>
  }
  auth: {
    bindProfile: (
      uid: string
    ) => Promise<{ ok: boolean; found: boolean; reason?: string }>
  }
  onboarding: {
    createProfile: (
      email: string,
      values: Record<string, string>
    ) => Promise<{ ok: true; profile: string } | { ok: false; error: string }>
    createProfileForFirebaseUser: (
      uid: string,
      email: string,
      values: Record<string, string>
    ) => Promise<{ ok: true; profile: string } | { ok: false; error: string }>
    finalize: (profile: string) => Promise<{ ok: boolean }>
  }
  onNotification: (method: string, cb: (params: any) => void) => () => void
  onStderr: (cb: (chunk: string) => void) => () => void
  onSidecarStatus: (cb: (status: SidecarStatusEvent) => void) => () => void
  onOpenProfilePicker: (cb: () => void) => () => void
  // Logs view: scrollback (per-window ring buffer in main, seeded from
  // the tail of `<profileDir>/zylch.log` and kept in sync as the engine
  // writes) + clear. Live streaming uses the separate `onLogLine`
  // subscription below (not `onStderr` — stderr is gated to WARNING+ by
  // the engine's console handler, the file is the rich DEBUG+ source).
  logs: {
    tail: () => Promise<string[]>
    clear: () => Promise<{ ok: boolean }>
  }
  onLogLine: (cb: (chunk: string) => void) => () => void
}

export type SidecarStatusEvent =
  | {
      alive: true
      profile: string
      // `ready` becomes true when the sidecar emits `engine.ready` —
      // i.e. all modules imported and the RPC dispatcher is serving.
      // Over the remote WebSocket transport there is no `engine.ready`;
      // `ready` is synthesised the instant the socket reaches OPEN.
      ready?: boolean
      bootMs?: number
      // Present only for the remote WebSocket transport: the endpoint the
      // window is connected to (e.g. `wss://desktop.mrcall.ai`). Lets the
      // IdentityBanner surface "Remote: …" so a remote session is obvious.
      remoteUrl?: string
    }
  | {
      alive: false
      profile: string
      exitCode: number | null
      code: string
      message: string
      hint?: string
    }

declare global {
  interface Window {
    zylch: ZylchAPI
  }
}

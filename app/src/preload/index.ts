import type { StripeConnectParams, StripeStatus, StripeTestResult } from '../renderer/src/stripe'
import { contextBridge, ipcRenderer } from 'electron'
import type {
  QontoConnectResult, QontoPublicationResult, QontoRemovalResult, QontoSyncResult,
  QontoTestResult, QontoTransactionResult
} from '../renderer/src/finance'
import type { MailboxMutationResult, MailboxTestResult } from '../renderer/src/types'
import type {
  MailboxDraft, MailboxDraftOutcome, MailboxDraftPatch, MailboxDraftResult
} from '../renderer/src/drafts'

type NotifyCb = (params: unknown) => void
const listeners = new Map<string, Set<NotifyCb>>()

type StderrCb = (chunk: string) => void
const stderrListeners = new Set<StderrCb>()

// `logs:line` is a SEPARATE channel from `sidecar:stderr`. Source:
// the main process tails `<profileDir>/zylch.log` (DEBUG+) and forwards
// new chunks here. We don't mix into the stderr stream because
// `useNarration` listens to stderr and would otherwise generate a
// narration LLM call on every DEBUG log line.
type LogLineCb = (chunk: string) => void
const logLineListeners = new Set<LogLineCb>()

interface WhatsAppThread {
  jid: string
  name: string | null
  phone: string | null
  is_group: boolean
  message_count: number
  last_at: string | null
  last_preview: string
  last_from_me: boolean
}

interface WhatsAppMessage {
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

ipcRenderer.on('sidecar:stderr', (_e, chunk: string) => {
  for (const cb of stderrListeners) {
    try {
      cb(chunk)
    } catch (e) {
      console.error('[preload] stderr handler error', e)
    }
  }
})

ipcRenderer.on('logs:line', (_e, chunk: string) => {
  for (const cb of logLineListeners) {
    try {
      cb(chunk)
    } catch (e) {
      console.error('[preload] logs:line handler error', e)
    }
  }
})

// Structured sidecar liveness/health events pushed by main when the
// child process spawns or dies. The renderer renders a banner from this.
export type SidecarStatusEvent =
  | {
      alive: true
      profile: string
      // `ready` is true once the engine has emitted `engine.ready` —
      // i.e. all engine modules are imported and the RPC dispatcher is
      // serving. Until then, mount-time RPCs would queue against a busy
      // sidecar and timeout client-side. The renderer shows a splash
      // while !ready on first boot of a brand-new profile. Over the remote
      // WebSocket transport there is no `engine.ready`; `ready` is
      // synthesised when the socket reaches OPEN.
      ready?: boolean
      // Boot duration in ms (only set on the ready:true event), for
      // diagnostics in the renderer console.
      bootMs?: number
      // Remote WebSocket transport only: the connected endpoint.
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
type StatusCb = (status: SidecarStatusEvent) => void
const statusListeners = new Set<StatusCb>()
// Cache the latest sidecar:status so late subscribers (e.g. AppInner's
// useEffect that mounts AFTER auth + bindProfile have already spawned
// the sidecar and triggered `engine.ready`) don't miss it. Without this
// the splash hangs forever if the sidecar's boot races past the React
// mount cycle (typical on a warm profile).
let lastSidecarStatus: SidecarStatusEvent | null = null
ipcRenderer.on('sidecar:status', (_e, status: SidecarStatusEvent) => {
  lastSidecarStatus = status
  console.log('[preload] sidecar:status', JSON.stringify(status))
  for (const cb of statusListeners) {
    try {
      cb(status)
    } catch (e) {
      console.error('[preload] status handler error', e)
    }
  }
})

type MenuCb = () => void
const openProfilePickerListeners = new Set<MenuCb>()
ipcRenderer.on('menu:openProfilePicker', () => {
  for (const cb of openProfilePickerListeners) {
    try {
      cb()
    } catch (e) {
      console.error('[preload] openProfilePicker handler error', e)
    }
  }
})

ipcRenderer.on('rpc:notification', (_e, msg: { method: string; params: unknown }) => {
  const set = listeners.get(msg.method)
  if (!set) return
  for (const cb of set) {
    try {
      cb(msg.params)
    } catch (e) {
      console.error('[preload] notification handler error', e)
    }
  }
})

type TokenRefreshHandler = (uid: string) => Promise<boolean>
let tokenRefreshSubscription: { handler: TokenRefreshHandler } | null = null

ipcRenderer.on('account:requestTokenRefresh', async (_event, payload: unknown) => {
  if (!payload || typeof payload !== 'object') return
  const { requestId, uid } = payload as { requestId?: unknown; uid?: unknown }
  if (typeof requestId !== 'number' || !Number.isSafeInteger(requestId) || requestId < 1) return
  const subscription = tokenRefreshSubscription
  let ok = false
  if (subscription && typeof uid === 'string' && uid.length > 0 && uid.trim() === uid) {
    try {
      ok = await subscription.handler(uid) === true && tokenRefreshSubscription === subscription
    } catch {
      ok = false
    }
  }
  ipcRenderer.send('account:tokenRefreshResult', { requestId, ok })
})

const call = <T = unknown>(method: string, params: unknown = {}, timeout?: number): Promise<T> =>
  ipcRenderer.invoke('rpc:call', method, params, timeout) as Promise<T>

const api = {
  drafts: {
    list: (params: { mailbox_id?: string } = {}) =>
      call<MailboxDraft[]>('drafts.list', params, 60000),
    get: (draftId: string) =>
      call<MailboxDraftResult>('drafts.get', { draft_id: draftId }, 60000),
    update: (params: MailboxDraftPatch) =>
      call<MailboxDraftResult>('drafts.update', params, 60000),
    send: (draftId: string, requestKey: string) =>
      call<MailboxDraftOutcome>('drafts.send', { draft_id: draftId, request_key: requestKey }, 120000),
    sendStatus: (draftId: string, requestKey: string) =>
      call<MailboxDraftOutcome>('drafts.send_status', { draft_id: draftId, request_key: requestKey }, 60000),
    trash: (draftId: string, requestKey: string) =>
      call<MailboxDraftOutcome>('drafts.trash', { draft_id: draftId, request_key: requestKey }, 60000)
  },
  system: {
    capabilities: () => call<{ chat_history_binding?: number }>('system.capabilities', {}, 15_000)
  },
  stripe: {
    status: () => call<StripeStatus>('stripe.status', {}, 30_000),
    test: (params: { api_key: string }) => call<StripeTestResult>('stripe.test', params, 60_000),
    connect: (params: StripeConnectParams) => call<StripeStatus>('stripe.connect', params, 60_000),
    disconnect: () => call<StripeStatus>('stripe.disconnect', {}, 30_000)
  },
  qonto: {
    status: () => call<{
      status: string; generation: number; account_count: number; source_access: boolean
      credential_stored: boolean; error?: string
    }>('qonto.status', {}, 30_000),
    test: (credentials: { credential_source: 'input'; login?: string; api_key?: string }) =>
      call<QontoTestResult>('qonto.test', credentials, 35_000),
    connect: (params: { credential_source: 'input'; login?: string; api_key?: string; challenge_id: string; account_ids: string[]; authority_confirmed: boolean; consent_version: number }) =>
      call<QontoConnectResult>('qonto.connect', params, 180_000),
    sync: () => call<QontoSyncResult>('qonto.sync', {}, 180_000),
    disconnect: () => call<QontoRemovalResult>('qonto.disconnect', {}, 30_000),
    deleteImportedData: (confirmed: boolean) => call<QontoRemovalResult>('qonto.delete_imported_data', { confirmed }, 30_000),
    prepare: (resume = false) => call<{ success?: boolean; summary?: string; attempted?: number; completed?: number; failed?: number; errors?: { detail: string }[] }>('qonto.prepare', { resume }, 600_000),
    publicationPreview: () => call<{ preview_id: string; fact_text: string; disclosure: string }>('qonto.publication_preview', {}, 30_000),
    publish: (previewId: string, confirmed: boolean, resume = false) => call<QontoPublicationResult>('qonto.publish', { preview_id: previewId, confirmed, resume }, 600_000),
    transaction: (sourceId: string) => call<QontoTransactionResult>('qonto.transaction', { source_id: sourceId }, 35_000)
  },
  llm: { models: (provider?: string) => call<{ provider: string; models: { id: string; label: string; provider: string }[]; available: boolean; reason: string }>('llm.models', provider ? { provider } : {}, 15_000) },
  usage: {
    reconcile: (cursor?: string) => call<{ recovered: number; unresolved: number; message: string; next_cursor: string | null }>('usage.reconcile', cursor ? { cursor } : {}, 65_000),
    today: () => call<{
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
    }>('usage.today')
  },
  tasks: {
    list: (params: { include_completed?: boolean; include_skipped?: boolean } = {}) =>
      call<any[]>('tasks.list', params),
    complete: (task_id: string, note?: string | null) =>
      call<{ ok: boolean }>('tasks.complete', { task_id, note: note ?? null }),
    reopen: (task_id: string) => call<{ ok: boolean }>('tasks.reopen', { task_id }),
    skip: (task_id: string) => call<{ ok: boolean }>('tasks.skip', { task_id }),
    pin: (task_id: string, pinned: boolean) =>
      call<{ ok: boolean }>('tasks.pin', { task_id, pinned }, 30000),
    reanalyze: (task_id: string) =>
      call<{
        ok: boolean
        action: 'kept' | 'closed' | 'updated'
        reason: string
        task_id: string
        usage?: Record<string, unknown>
      }>('tasks.reanalyze', { task_id }, 120000),
    // Returns the open tasks whose sources reference emails in the given
    // thread. Used by the Inbox "Open" button: we always navigate to the
    // Tasks view and filter to these ids, even when the list is empty or
    // has exactly one element. No direct-open shortcut.
    listByThread: (thread_id: string) =>
      call<any[]>('tasks.list_by_thread', { thread_id }, 15000),
    // Manual cleanup buttons (Settings → Maintenance). Equivalent to
    // the sweep run automatically at the end of every /update — runs
    // the same workers, but on demand. Long timeout (5 min) since
    // each cluster is one LLM call and a busy account can have ~10
    // arbitratable clusters.
    dedupNow: () =>
      call<{
        clusters_examined: number
        clusters_with_dups: number
        tasks_closed: number
        skipped_recently_reopened: number
        skipped_oversize: number
        no_llm: boolean
      }>('tasks.dedup_now', {}, 5 * 60 * 1000),
    // Agentic solve: fires SOLVE_SYSTEM_PROMPT against the LLM with
    // the task's pre-built context (original email + memory blobs).
    // The result lands here only after the run completes; the live
    // event stream arrives via the `tasks.solve.event` notification
    // and `tasks.solve.approve` / `tasks.solve.cancel` drive
    // approvals + abort. 10-min ceiling matches the engine's
    // internal max_turns budget.
    solve: (task_id: string, instructions?: string) =>
      call<{ ok: boolean; result?: unknown; error?: string }>(
        'tasks.solve',
        { task_id, instructions: instructions ?? '' },
        10 * 60 * 1000
      ),
    solveApprove: (
      tool_use_id: string,
      payload: { approved: boolean; edited_input?: Record<string, unknown> | null }
    ) =>
      call<{ ok: boolean }>('tasks.solve.approve', {
        tool_use_id,
        approved: payload.approved,
        edited_input: payload.edited_input ?? null
      }),
    // tasks.solve.cancel(task_id?) — with task_id (new engine) cancels
    // the asyncio task running that solve (works for queued and active).
    // Without task_id, falls back to the legacy "cancel active executor's
    // pending approvals" path on older engines.
    solveCancel: (task_id?: string) =>
      call<{ ok: boolean; task_id?: string; cancelled_pending?: number; error?: string }>(
        'tasks.solve.cancel',
        task_id ? { task_id } : {},
        10000
      )
  },
  memory: {
    reconsolidateNow: () =>
      call<{
        ok: boolean
        error?: string
        groups_examined?: number
        blobs_examined?: number
        blobs_merged?: number
        blobs_kept_distinct?: number
        pair_cap_hit?: boolean
        no_llm?: boolean
        // Another daemon on the same company store holds the sweep lock:
        // the sweep runs once per company, and this engine was not it.
        skipped?: boolean
        reason?: string
      }>('memory.reconsolidate_now', {}, 5 * 60 * 1000),
    // ── Company memory key (shared memory, 2026-09) ──
    // The engine mints; the app only shows, copies, and pastes. A pasted
    // key goes through preview (the echo) and join — never through
    // settings.update, which refuses MEMORY_KEY.
    keyMint: () => call<{ key: string; minted: boolean }>('memory.key_mint', {}, 30000),
    keyValidate: (key: string) =>
      call<{ well_formed: boolean; reason: string }>('memory.key_validate', { key }, 10000),
    status: () =>
      call<{
        has_key: boolean
        available: boolean
        reason: string
        self_notion?: string | null
        blob_count?: number
        fact_count?: number
        contributors?: string[]
      }>('memory.status', {}, 30000),
    joinPreview: (key: string) =>
      call<{
        well_formed: boolean
        exists: boolean
        reason: string
        self_notion?: string | null
        blob_count?: number
        fact_count?: number
        contributors?: string[]
      }>('memory.join_preview', { key }, 30000),
    join: (key: string) =>
      call<{
        ok: boolean
        reason?: string
        already?: boolean
        merged?: Record<string, number>
        self_notion?: string | null
        blob_count?: number
        contributors?: string[]
      }>('memory.join', { key }, 5 * 60 * 1000)
  },
  chat: {
    send: (
      message: string,
      conversation_history: unknown[] = [],
      opts: {
        conversationId?: string; context?: Record<string, unknown>
        historyMode?: 'managed_finance'; historyHandle?: string; historyRevision?: number
      } = {}
    ) =>
      call<any>(
        'chat.send',
        {
          message,
          conversation_history,
          conversation_id: opts.conversationId ?? 'general',
          context: opts.context ?? {},
          ...(opts.historyMode ? { history_mode: opts.historyMode } : {}),
          ...(opts.historyHandle !== undefined ? { history_handle: opts.historyHandle } : {}),
          ...(opts.historyRevision !== undefined ? { history_revision: opts.historyRevision } : {})
        },
        600000
      ),
    approve: (
      tool_use_id: string,
      approvedOrOpts:
        | boolean
        | { mode: 'once' | 'session' | 'deny'; edited_input?: Record<string, unknown> } = true
    ) => {
      // Back-compat: `approve(id, true/false)` still works. Preferred
      // form is `approve(id, { mode, edited_input? })`. `edited_input`
      // carries the user's edits from the approval card (corrected
      // recipient / body); the engine swaps it in before the tool runs.
      const payload: Record<string, unknown> = { tool_use_id }
      if (typeof approvedOrOpts === 'boolean') {
        payload.approved = approvedOrOpts
      } else {
        payload.mode = approvedOrOpts.mode
        if (approvedOrOpts.edited_input) {
          payload.edited_input = approvedOrOpts.edited_input
        }
      }
      return call<{ ok: boolean }>('chat.approve', payload)
    }
  },
  preparation: {
    status: () => call<any>('preparation.status', {}),
    pause: () => call<any>('preparation.pause', {}),
    // A person ends the pause; `since` (YYYY-MM-DD) leaves older mail alone.
    unpause: (since?: string) => call<any>('preparation.unpause', since ? { since } : {}),
    // Bounded work may still take time; a transport timeout does not cancel it.
    resume: () => call<any>('preparation.resume', {}, 60 * 60 * 1000),
    resetFailures: (stage: string, source: string) =>
      call<{ reset: boolean }>('preparation.reset_failures', { stage, source })
  },
  update: {
    // 12h ceiling — a first sync on a busy inbox can legitimately take
    // 1–4h (IMAP pull + memory extraction + task detection over every
    // thread). The old 10-minute timeout was giving users a bogus
    // "rpc timeout: update.run" error on new profiles.
    run: () => call<any>('update.run', {}, 12 * 3600 * 1000)
  },
  sync: {
    // Data-fetch only (email + WhatsApp); skips memory + tasks. Same
    // 12h ceiling as update.run since the IMAP pull is the slowest part
    // and is shared between the two.
    run: (params: { days_back?: number } = {}) =>
      call<{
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
      }>('sync.run', params, 12 * 3600 * 1000)
  },
  setup: {
    // Read-only snapshot driving the gating of the Train / Update cards
    // on the Update view. Default RPC timeout is fine — this is a single
    // SQL query plus three indexed lookups.
    state: () =>
      call<{
        has_synced: boolean
        has_trained: boolean
        emails_count: number
        whatsapp_messages_count: number
        agents_trained: string[]
        emails_analyzed_count?: number | null
        emails_pending_analysis?: number | null
        last_email_analyzed_at?: string | null
        mailboxes?: Array<{
          mailbox_id: string
          address: string
          emails_count: number
          emails_pending_analysis: number
        }>
      }>('setup.state', {})
  },
  workspace: {
    status: () => ipcRenderer.invoke('workspace:status') as Promise<
      | { available: true; uid: string; email: string; engineWsUrl: string; descriptorPath: string; command: string }
      | { available: false; reason: string }
    >
  },
  agents: {
    // Runs the 3 personalised-agent trainers serially (memory_message —
    // channel-aware over email + WhatsApp; task_email — task detection;
    // emailer — writing style). Each step emits `agents.train.progress`
    // with `{pct, step, total, current, message}`. 30-min ceiling: each
    // trainer is one LLM round-trip on Opus-sized samples (~30-60s); the
    // ceiling absorbs slow networks + a long mailbox.
    trainAll: () =>
      call<{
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
      }>('agents.train_all', {}, 30 * 60 * 1000)
  },
  emails: {
    listByThread: (threadId: string) =>
      call<any>('emails.list_by_thread', { thread_id: threadId }, 60000),
    // `mailbox_id` restricts the rows to one mailbox; absent, every
    // active mailbox contributes (docs/ipc-contract.md, `emails.*`).
    listInbox: (params: { limit?: number; offset?: number; mailbox_id?: string } = {}) =>
      call<{ threads: any[] }>(
        'emails.list_inbox',
        {
          limit: params.limit ?? 50,
          offset: params.offset ?? 0,
          ...(params.mailbox_id ? { mailbox_id: params.mailbox_id } : {})
        },
        30000
      ),
    listSent: (params: { limit?: number; offset?: number; mailbox_id?: string } = {}) =>
      call<{ threads: any[] }>(
        'emails.list_sent',
        {
          limit: params.limit ?? 50,
          offset: params.offset ?? 0,
          ...(params.mailbox_id ? { mailbox_id: params.mailbox_id } : {})
        },
        30000
      ),
    search: (params: {
      query: string
      folder?: 'inbox' | 'sent' | 'all'
      limit?: number
      offset?: number
      mailbox_id?: string
    }) =>
      // Search scans the entire owner mailbox in-memory on the engine
      // side, so a long mailbox + body matching can take a beat. 30s
      // matches list_inbox / list_sent.
      call<{ threads: any[] }>(
        'emails.search',
        {
          query: params.query,
          folder: params.folder ?? 'inbox',
          limit: params.limit ?? 50,
          offset: params.offset ?? 0,
          ...(params.mailbox_id ? { mailbox_id: params.mailbox_id } : {})
        },
        30000
      ),
    pin: (threadId: string, pinned: boolean) =>
      call<{ ok: boolean; affected: number }>(
        'emails.pin',
        { thread_id: threadId, pinned },
        15000
      ),
    markRead: (threadId: string) =>
      call<{ ok: boolean; affected: number }>(
        'emails.mark_read',
        { thread_id: threadId },
        15000
      ),
    archive: (threadId: string) =>
      // IMAP MOVE can take a few seconds per mailbox (network + folder
      // lookup) so we give this a comfortable 60s ceiling — the renderer
      // shows a spinner in the archive button until it resolves. A
      // login, connection or missing-message failure is an answer
      // (`ok: false` with the mailbox's `error`), not a rejection.
      call<{
        ok: boolean
        archived: number
        mailboxes: Array<{
          mailbox_id: string
          attempted: number
          moved: number
          error: string | null
        }>
      }>('emails.archive', { thread_id: threadId }, 60000),
    deleteLocal: (threadId: string) =>
      // Local-only soft delete: instant, no network. Method name
      // `deleteLocal` on this side to keep the "never touches IMAP"
      // promise visible at every call site.
      call<{ ok: boolean; deleted: number }>(
        'emails.delete',
        { thread_id: threadId },
        15000
      )
  },
  // ── Mailboxes (additional IMAP accounts; the primary is read-only here) ──
  // Refusals are answers ({ok: false, status, message}), never rejections;
  // no result carries a password. test/add/update log in to the server,
  // hence the 60s ceiling.
  mailboxes: {
    list: () => call<{ mailboxes: any[] }>('mailboxes.list', {}, 30000),
    presets: () => call<{ presets: any[] }>('mailboxes.presets', {}, 30000),
    test: (params: {
      address: string
      password: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
    }) => call<MailboxTestResult>('mailboxes.test', params, 60000),
    add: (params: {
      address: string
      password: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
      preset?: string
    }) =>
      call<MailboxMutationResult>(
        'mailboxes.add',
        params,
        60000
      ),
    update: (params: {
      mailbox_id: string
      imap_host?: string
      imap_port?: number
      smtp_host?: string
      smtp_port?: number
      password?: string
      preset?: string
    }) =>
      call<MailboxMutationResult>(
        'mailboxes.update',
        params,
        60000
      ),
    remove: (mailboxId: string) =>
      call<MailboxMutationResult>(
        'mailboxes.remove',
        { mailbox_id: mailboxId },
        15000
      )
  },
  files: {
    select: (): Promise<string[]> =>
      ipcRenderer.invoke('dialog:selectFiles') as Promise<string[]>,
    selectDirectories: (): Promise<string[]> =>
      ipcRenderer.invoke('dialog:selectDirectories') as Promise<string[]>
  },
  profile: {
    // Returns `{id, email}` for the profile this window's sidecar is
    // bound to. `id` is the on-disk directory name (Firebase UID,
    // stable across email changes — safe as a localStorage key); `email`
    // is the human-friendly display label read from the profile's `.env`.
    current: (): Promise<{ id: string; email: string | null }> =>
      ipcRenderer.invoke('profile:current') as Promise<{
        id: string
        email: string | null
      }>
  },
  profiles: {
    // Each entry carries `{id, email}` so renderer pickers can show the
    // email; the dir name is a Firebase UID.
    list: (): Promise<Array<{ id: string; email: string | null }>> =>
      ipcRenderer.invoke('profiles:list') as Promise<
        Array<{ id: string; email: string | null }>
      >,
    create: (email: string, values: Record<string, string>) =>
      call<{ ok: boolean; profile: string }>('profiles.create', { email, values }, 30000)
  },
  window: {
    // Opens a new auth-pending window. `id` is the on-disk profile dir
    // (Firebase UID); its email is used by main to pre-fill the SignIn
    // screen as a hint. Actual profile binding happens after signin
    // keyed by the Firebase UID returned from Firebase Auth.
    openForProfile: (id: string): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('window:openForProfile', id) as Promise<{ ok: boolean }>
  },
  narration: {
    summarize: (lines: string[], context: string = '') =>
      call<{ text: string; paused?: string }>('narration.summarize', { lines, context }, 15000),
    predict: (message: string, context: string = '') =>
      call<{ text: string; paused?: string }>('narration.predict', { message, context }, 15000)
  },
  settings: {
    schema: () =>
      call<{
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
      }>('settings.schema', {}, 30000),
    get: () => call<{ values: Record<string, string> }>('settings.get', {}, 30000),
    // One secret, in clear, by name — the deliberate counterpart to
    // `get`'s mask. Exposed for the company memory key, which must be
    // visible and copyable to its holder; the engine refuses any key
    // that is not a secret field.
    getSecret: (key: string) =>
      call<{ key: string; value: string }>('settings.get_secret', { key }, 30000),
    update: (updates: Record<string, string>) =>
      call<{ ok: boolean; applied: string[]; skipped_unchanged: string[] }>(
        'settings.update',
        { updates },
        30000
      ),
    // ── Backend location (per-installation, cross-machine transport) ──
    // These are renderer-only IPCs (no sidecar): the choice of LOCAL
    // stdio vs REMOTE WebSocket is a property of THIS machine, persisted
    // machine-global in ~/.zylch/backend-config.json, read at
    // window-creation time to pick the transport.
    getBackendLocation: (): Promise<{ location: 'local' | 'remote'; url?: string }> =>
      ipcRenderer.invoke('settings:getBackendLocation') as Promise<{
        location: 'local' | 'remote'
        url?: string
      }>,
    setBackendLocation: (
      location: 'local' | 'remote',
      url?: string
    ): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('settings:setBackendLocation', location, url) as Promise<{
        ok: boolean
      }>,
    // Opens a transient WS to `url` with the current Firebase token and
    // calls account.who_am_i, reporting the identity on success or the
    // classified failure (401 / 403 / refused / timeout) otherwise.
    // Diagnostic only — does not change the saved config or the live
    // client.
    testBackendConnection: (
      url: string
    ): Promise<
      | { ok: true; signedIn: boolean; uid?: string; email?: string | null }
      | { ok: false; code: string; message: string }
    > =>
      ipcRenderer.invoke('backend:testConnection', url) as Promise<
        | { ok: true; signedIn: boolean; uid?: string; email?: string | null }
        | { ok: false; code: string; message: string }
      >
  },
  sidecar: {
    restart: (): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('sidecar:restart') as Promise<{ ok: boolean }>
  },
  provision: {
    // Vendor-side provisioning (B4). POSTs this window's bound profile's
    // Settings values to provisiond so a vendor-hosted zylch-server@<uid>
    // daemon can be reconciled up. Requires a Firebase ID token already
    // pushed via account.pushToken. `code` is one of: 'not_signed_in',
    // 'no_profile', 'already_provisioned', 'session_expired',
    // 'bad_request', 'network_error', 'server_error', 'no_window'.
    start: (): Promise<
      | { ok: true; uid: string; state: 'preparing' }
      | { ok: false; code: string; message: string }
    > =>
      ipcRenderer.invoke('provision:start') as Promise<
        | { ok: true; uid: string; state: 'preparing' }
        | { ok: false; code: string; message: string }
      >,
    // Polls provisiond's status route for the signed-in uid. `state` is
    // one of 'active' | 'preparing' | 'problem' | 'not_provisioned'.
    status: (): Promise<
      | { ok: true; state: 'active' | 'preparing' | 'problem' | 'not_provisioned' }
      | { ok: false; code: string; message: string }
    > =>
      ipcRenderer.invoke('provision:status') as Promise<
        | { ok: true; state: 'active' | 'preparing' | 'problem' | 'not_provisioned' }
        | { ok: false; code: string; message: string }
      >
  },
  account: {
    onTokenRefreshRequest: (handler: TokenRefreshHandler): (() => void) => {
      const subscription = { handler }
      tokenRefreshSubscription = subscription
      return () => {
        if (tokenRefreshSubscription === subscription) tokenRefreshSubscription = null
      }
    },
    // Out-of-band Firebase token push to the MAIN process (Phase 2,
    // cross-machine transport). This is the CANONICAL token path: main
    // needs a token to open the remote WebSocket handshake BEFORE any RPC
    // channel exists, so the token cannot ride in-band over
    // `account.set_firebase_token`. Main caches it per window; in LOCAL
    // mode it forwards into the engine via `account.set_firebase_token`
    // (preserving today's effect — the local engine needs the in-memory
    // token for outbound StarChat / mrcall calls); in REMOTE mode the WS
    // client uses it for the `Authorization: Bearer` handshake header and
    // `auth.refresh`. Wired from `firebase/authUtils.ts setTokenPusher`.
    pushToken: (args: {
      uid: string
      email: string | null
      idToken: string
      expiresAtMs: number
      // Firebase REFRESH token — lets the engine refresh the ID token
      // server-side for headless / remote operation (WS `auth.refresh`
      // and the local `account.set_firebase_token` path).
      refreshToken: string
    }): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('account:pushToken', args) as Promise<{ ok: boolean }>,
    // Push a freshly-issued Firebase ID token from the renderer DIRECTLY
    // into the engine over JSON-RPC. Kept for back-compat; the canonical
    // flow is `pushToken` above (which also covers the remote-WS handshake
    // that this in-band RPC cannot reach). Safe to keep calling — over WS
    // the engine derives its session from the verified handshake token, so
    // a redundant set_firebase_token is harmless.
    setFirebaseToken: (args: {
      uid: string
      email: string | null
      idToken: string
      expiresAtMs: number
    }): Promise<{ ok: boolean }> =>
      call<{ ok: boolean }>('account.set_firebase_token', {
        uid: args.uid,
        email: args.email,
        id_token: args.idToken,
        expires_at_ms: args.expiresAtMs
      }),
    // Drop the engine's cached session (renderer-driven signout).
    signOut: (): Promise<{ ok: boolean }> =>
      call<{ ok: boolean }>('account.sign_out', {}),
    // Read-only "what does the engine think my session is?" Never
    // echoes the token itself.
    whoAmI: (): Promise<{
      signed_in: boolean
      uid?: string
      email?: string | null
      expires_at_ms?: number
    }> => call('account.who_am_i', {}),
    // GET the user's MrCall credit balance via mrcall-agent's
    // /api/desktop/llm/balance proxy. Used by the Settings card when
    // SYSTEM_LLM_PROVIDER == 'mrcall'. Returns the server payload
    // verbatim, OR `{error: 'auth_expired'}` when the cached Firebase
    // ID token was rejected (renderer should refresh + retry).
    balance: (): Promise<
      | {
          balance_credits: number
          balance_micro_usd: number
          balance_usd: number
          granularity_micro_usd?: number
          estimate_messages_remaining?: number
        }
      | { error: 'auth_expired' }
    > => call('account.balance', {}, 15000)
  },
  sms: {
    // Read/write the per-business SMS sender (SMS_FROM, <=11 chars) used as
    // the `from` of /api/desktop/sms/send. Backed by mrcall-agent -> StarChat.
    // Returns {error:'auth_expired'} on a 401 (renderer should refresh + retry).
    getSender: (): Promise<{ sender: string; business_id?: string } | { error: 'auth_expired' }> =>
      call('sms.get_sender', {}, 15000),
    setSender: (
      sender: string
    ): Promise<{ sender: string; business_id?: string } | { error: 'auth_expired' }> =>
      call('sms.set_sender', { sender }, 15000)
  },
  mrcall: {
    // Lists businesses owned/managed by the signed-in user. Mirrors the
    // dashboard's `Business.checkUserHasBusinesses` call (POST
    // /mrcall/v1/{realm}/crm/business/search). Throws a -32010 error
    // when no Firebase session is set; the renderer should treat that
    // as "show signin again".
    listMyBusinesses: (params: { offset?: number; limit?: number } = {}) =>
      call<{ businesses: unknown[]; role: string }>(
        'mrcall.list_my_businesses',
        { offset: params.offset ?? 0, limit: params.limit ?? 100 },
        30000
      ),
    // Filtered business lookup (customer service): resolve a business by
    // email / name / phone / VAT. StarChat applies role-based owner
    // scoping (admin → cross-owner, owner → own). Same -32010 when no
    // Firebase session is set.
    searchBusinesses: (
      params: {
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
      } = {}
    ) =>
      call<{ businesses: unknown[]; role: string }>(
        'mrcall.search_businesses',
        { ...params, offset: params.offset ?? 0, limit: params.limit ?? 100 },
        30000
      )
  },
  google: {
    calendar: {
      // Starts the PKCE flow on :19275. Returns the connected Gmail
      // address on success. The consent URL is delivered separately
      // via the `google.calendar.auth_url_ready` notification, which
      // the renderer listens for and opens in the user's default
      // browser via window.zylch.shell.openExternal.
      // Long timeout: user has up to 5 min to consent + 2FA.
      connect: () =>
        call<{ ok: boolean; email: string; scope: string }>(
          'google.calendar.connect',
          {},
          330000
        ),
      // Drop the stored Calendar tokens for the active session.
      disconnect: () => call<{ ok: boolean }>('google.calendar.disconnect', {}),
      // {connected, signed_in, email?} — never echoes a token.
      // `signed_in` is false pre-Firebase-token-handshake; the renderer
      // should treat that as "idle, not connected" without surfacing an
      // error. Older engines without `signed_in` always have a session
      // by the time they answer, so undefined → assume signed in.
      status: () =>
        call<{ connected: boolean; signed_in?: boolean; email?: string | null }>(
          'google.calendar.status',
          {}
        ),
      // User closed the browser without consenting — release :19275.
      cancel: () => call<{ cancelled: boolean }>('google.calendar.cancel', {})
    }
  },
  whatsapp: {
    // Spawns a neonize client and awaits QR scan + connect. The QR is
    // delivered separately via the `whatsapp.qr_ready` notification —
    // payload `{ png_base64?: string, qr_text?: string | null }` — so
    // the renderer can render the image as soon as it arrives without
    // blocking on the connect resolution. 5-minute soft cap from the
    // engine; 5.5 min on the wire to avoid client-side races.
    connect: () =>
      call<{
        ok: boolean
        phone?: string | null
        display_name?: string | null
        reason?: string
      }>('whatsapp.connect', {}, 330000),
    // forget_session=true also removes ~/.zylch/.../whatsapp.db so the
    // next connect requires a new QR (used as "Forget device").
    disconnect: (forgetSession = false) =>
      call<{ ok: boolean; forgot: boolean; error?: string }>(
        'whatsapp.disconnect',
        { forget_session: forgetSession }
      ),
    // {connected, has_session, phone?, display_name?} — does NOT spin
    // up neonize, just peeks at module state + on-disk session file.
    status: () =>
      call<{
        connected: boolean
        has_session: boolean
        phone?: string | null
        display_name?: string | null
      }>('whatsapp.status', {}),
    cancel: () => call<{ cancelled: boolean }>('whatsapp.cancel', {}),
    listThreads: (params?: { limit?: number; offset?: number }) =>
      call<{
        threads: WhatsAppThread[]
        total_messages?: number
        owner_id?: string
        breakdown_by_server?: Record<string, number>
        error?: string
      }>('whatsapp.list_threads', {
        limit: params?.limit ?? 200,
        offset: params?.offset ?? 0
      }),
    listMessages: (params: { chat_jid: string; limit?: number; offset?: number }) =>
      call<{ messages: WhatsAppMessage[]; error?: string }>(
        'whatsapp.list_messages',
        {
          chat_jid: params.chat_jid,
          limit: params.limit ?? 200,
          offset: params.offset ?? 0
        }
      ),
    // Free-text search over the local store (message text / transcription /
    // sender + contact name / phone). Returns matching chats in the same
    // shape as listThreads (+ optional match_snippet per row). DB-only.
    searchMessages: (params: { query: string; limit?: number }) =>
      call<{
        threads: WhatsAppThread[]
        query?: string
        error?: string
      }>('whatsapp.search_messages', { query: params.query, limit: params.limit ?? 200 }, 30000),
    // Send a text message to an existing chat over the LIVE connection.
    // Returns the just-sent message in listMessages row shape so the
    // renderer can append it without a full reload. 30 s — covers the
    // blocking neonize FFI send + a slow network round-trip.
    sendMessage: (params: { chat_jid: string; text: string }) =>
      call<{ ok: boolean; message?: WhatsAppMessage; error?: string }>(
        'whatsapp.send_message',
        { chat_jid: params.chat_jid, text: params.text },
        30000
      )
  },
  shell: {
    // Open a URL in the user's default browser. Used by the Calendar
    // OAuth flow (and any future link-out from the renderer) so
    // consent pages don't render inside an Electron BrowserWindow,
    // which would lose the system password manager and make 2FA
    // awkward.
    openExternal: (url: string): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('shell:openExternal', url) as Promise<{ ok: boolean }>
  },
  signin: {
    // Drives the "Continue with Google" button on the Firebase signin
    // screen. The main process runs the full PKCE OAuth flow on
    // 127.0.0.1:19276 (engine isn't up yet in onboarding mode) and
    // returns a Google id_token; the renderer hands that to Firebase
    // via signInWithCredential. Long timeout: user has up to 5 min to
    // complete consent + 2FA in their default browser.
    googleStart: (): Promise<{
      ok: boolean
      idToken?: string
      email?: string | null
      error?: string
    }> =>
      ipcRenderer.invoke('signin:googleStart') as Promise<{
        ok: boolean
        idToken?: string
        email?: string | null
        error?: string
      }>,
    // Abort an in-flight Google signin (e.g. user closed the browser
    // tab and clicked Cancel). Releases :19276.
    googleCancel: (): Promise<{ cancelled: boolean }> =>
      ipcRenderer.invoke('signin:googleCancel') as Promise<{ cancelled: boolean }>
  },
  auth: {
    // Ask main to attach a sidecar bound to ~/.zylch/profiles/<uid>/
    // to the calling window IN-PLACE (same renderer context, Firebase
    // auth state preserved). Returns:
    //   { ok: true,  found: true  } — sidecar attached, render AppInner
    //   { ok: true,  found: false } — no profile dir for this uid, render Onboarding
    //   { ok: false, found: ?,    reason } — bind refused (e.g. window already bound)
    bindProfile: (
      uid: string
    ): Promise<{ ok: boolean; found: boolean; reason?: string }> =>
      ipcRenderer.invoke('auth:bindProfile', uid) as Promise<{
        ok: boolean
        found: boolean
        reason?: string
      }>
  },
  onboarding: {
    // Creates a profile directly on disk — NO sidecar involved. Used
    // exclusively from the first-run wizard. Returns ok=false with an
    // `error` string on validation / filesystem errors (the renderer
    // surfaces it inline).
    createProfile: (
      email: string,
      values: Record<string, string>
    ): Promise<{ ok: true; profile: string } | { ok: false; error: string }> =>
      ipcRenderer.invoke('onboarding:createProfile', email, values) as Promise<
        { ok: true; profile: string } | { ok: false; error: string }
      >,
    // Firebase-aware variant: profile directory is named after the
    // Firebase UID (immutable), .env carries OWNER_ID + EMAIL_ADDRESS.
    createProfileForFirebaseUser: (
      uid: string,
      email: string,
      values: Record<string, string>
    ): Promise<{ ok: true; profile: string } | { ok: false; error: string }> =>
      ipcRenderer.invoke(
        'onboarding:createProfileForFirebaseUser',
        uid,
        email,
        values
      ) as Promise<{ ok: true; profile: string } | { ok: false; error: string }>,
    // After createProfile{,ForFirebaseUser} succeeds, the wizard
    // calls finalize to attach a sidecar to the SAME window (in-place
    // — keeps Firebase auth state alive across the transition).
    finalize: (profile: string): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('onboarding:finalize', profile) as Promise<{ ok: boolean }>
  },
  onNotification: (method: string, cb: NotifyCb): (() => void) => {
    let set = listeners.get(method)
    if (!set) {
      set = new Set()
      listeners.set(method, set)
    }
    set.add(cb)
    return () => set!.delete(cb)
  },
  onStderr: (cb: StderrCb): (() => void) => {
    stderrListeners.add(cb)
    return () => {
      stderrListeners.delete(cb)
    }
  },
  onSidecarStatus: (cb: StatusCb): (() => void) => {
    statusListeners.add(cb)
    // Replay the most recent status so a subscriber that mounted after
    // `engine.ready` already fired still receives it (and the splash
    // can dismiss). Errors here are isolated — they must not prevent
    // the subscription from being recorded.
    if (lastSidecarStatus) {
      try {
        cb(lastSidecarStatus)
      } catch (e) {
        console.error('[preload] status replay error', e)
      }
    }
    return () => {
      statusListeners.delete(cb)
    }
  },
  onOpenProfilePicker: (cb: MenuCb): (() => void) => {
    openProfilePickerListeners.add(cb)
    return () => {
      openProfilePickerListeners.delete(cb)
    }
  },
  // Logs view: scrollback (per-window buffer in main, seeded from the
  // tail of `<profileDir>/zylch.log` and grown as the engine writes more)
  // + live `onLogLine` subscription for new chunks. `clear()` wipes
  // ONLY the in-memory buffer for this window (the file on disk
  // untouched).
  logs: {
    tail: (): Promise<string[]> => ipcRenderer.invoke('logs:tail') as Promise<string[]>,
    clear: (): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke('logs:clear') as Promise<{ ok: boolean }>
  },
  onLogLine: (cb: LogLineCb): (() => void) => {
    logLineListeners.add(cb)
    return () => {
      logLineListeners.delete(cb)
    }
  }
}

contextBridge.exposeInMainWorld('zylch', api)

export type ZylchAPI = typeof api

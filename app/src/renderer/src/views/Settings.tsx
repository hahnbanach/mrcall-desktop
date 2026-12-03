import StripeCard from '../components/StripeCard'
import * as React from 'react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { errorMessage, isProfileLockedError } from '../lib/errors'
import Icon from '../components/Icon'
import DailyBudget from '../components/DailyBudget'
import QontoCard from '../components/QontoCard'
import ModelPolicy, { MODEL_FIELDS } from '../components/ModelPolicy'
import ConnectGoogleCalendar from './ConnectGoogleCalendar'
import ConnectWhatsApp from './ConnectWhatsApp'
import { performSignOut } from '../App'
import { auth } from '../firebase/config'
import { ensureEngineSession, onAuthSessionInvalidated, isAuthSessionActive } from '../firebase/authUtils'
import { onAuthStateChanged } from 'firebase/auth'
import { businessQueries, checkedBusinesses, createBusinessLookup, boundedBusinessLookup, businessSearchError, businessSearchMessage, type Business } from '../lib/businessSearch'
import type { Mailbox, MailboxPreset, MailboxStatus } from '../types'
import { MAILBOXES_CHANGED_EVENT } from '../lib/mailboxes'

type FieldType = 'text' | 'password' | 'number' | 'select' | 'textarea' | 'model'

/** One friendly model tier in a `type: 'model'` dropdown. `value` is the
 *  canonical Anthropic model id written to the .env; `label` is the tier
 *  name shown to the user. Supplied by the engine schema (single source). */
interface ModelChoice {
  value: string
  label: string
  note?: string
}

interface FieldDescriptor {
  key: string
  label: string
  type: FieldType
  group: string
  optional?: boolean
  options?: string[]
  /** For `type: 'model'`: the tier dropdown (Haiku/Sonnet/Opus/Fable). */
  model_choices?: ModelChoice[]
  /** For `type: 'model'`: canonical id greyed as the recommended pick. */
  suggested?: string
  help?: string
  secret?: boolean
  /** Render a native folder picker next to the text input. */
  picker?: 'directory' | 'directories'
  /** Hint shown when the value is unset: placeholder for text/number
   *  inputs, and the implicit first choice for selects. */
  default?: string
}

const SECRET_PLACEHOLDER = '<set>'

export default function Settings(): JSX.Element {
  const [fields, setFields] = useState<FieldDescriptor[]>([])
  const [loaded, setLoaded] = useState<Record<string, string>>({})
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState<{
    kind: 'idle' | 'success' | 'error' | 'progress'
    text: string
  }>({ kind: 'idle', text: '' })
  const [error, setError] = useState<string | null>(null)

  const [contextStale, setContextStale] = useState(false)
  const dirtyRef = useRef(false)
  const savingRef = useRef(false)
  const loadGeneration = useRef(0)
  const loadedBackend = useRef<string | null>(null)
  const reloadRef = useRef<() => void>(() => {})

  // A settings snapshot belongs to one transport. Reconnection invalidates it;
  // preserve drafts for inspection, but require a discard before saving again.
  useEffect(() => {
    let mounted = true
    const load = async () => {
      const request = ++loadGeneration.current
      setLoading(true)
      try {
        const backend = await window.zylch.settings.getBackendLocation()
        const [schema, current] = await Promise.all([
          window.zylch.settings.schema(), window.zylch.settings.get()
        ])
        if (!mounted || request !== loadGeneration.current) return
        loadedBackend.current = JSON.stringify(backend)
        setFields((schema.fields || []).filter((f) => !HIDDEN_SETTINGS_KEYS.has(f.key)))
        setLoaded(current.values || {})
        setContextStale(false)
        setError(null)
      } catch {
        if (mounted && request === loadGeneration.current) {
          setContextStale(true)
          setError('Could not load engine settings. Check the backend connection below, then reload.')
        }
      } finally {
        if (mounted && request === loadGeneration.current) setLoading(false)
      }
    }
    reloadRef.current = () => {
      setEdits({})
      dirtyRef.current = false
      void load()
    }
    void load()
    const off = window.zylch.onSidecarStatus(event => {
      ++loadGeneration.current
      if (!event.alive || !event.ready) {
        setContextStale(true)
        setLoading(false)
        return
      }
      if (savingRef.current) return
      if (dirtyRef.current) {
        setContextStale(true)
        setLoading(false)
      } else void load()
    })
    return () => { mounted = false; ++loadGeneration.current; off() }
  }, [])

  // Group fields for rendering.
  const grouped = useMemo(() => {
    const out = new Map<string, FieldDescriptor[]>()
    for (const f of fields) {
      const arr = out.get(f.group) || []
      arr.push(f)
      out.set(f.group, arr)
    }
    return Array.from(out.entries())
  }, [fields])

  // Compute the set of changes that will actually go to the wire.
  const changes = useMemo(() => {
    const out: Record<string, string> = {}
    for (const f of fields) {
      if (!(f.key in edits)) continue
      const newV = edits[f.key]
      const oldV = loaded[f.key] ?? ''
      // Secrets: skip if user left the placeholder unchanged.
      if (f.secret && newV === SECRET_PLACEHOLDER) continue
      if (newV === oldV) continue
      out[f.key] = newV
    }
    return out
  }, [edits, loaded, fields])

  const hasChanges = Object.keys(changes).length > 0
  dirtyRef.current = hasChanges
  savingRef.current = saving

  const handleChange = (key: string, value: string) => {
    setEdits((prev) => ({ ...prev, [key]: value,
      ...(key === 'LLM_MODEL_PRESET' && value !== 'custom' ? {
        MODEL_MEMORY_EXTRACT: '', MODEL_MEMORY_MERGE: '', MODEL_TASK_DETECTION: '',
        MODEL_REANALYZE: '', MODEL_DEDUP: ''
      } : {}) }))
  }
  const savedProvider = loaded.LLM_PROVIDER || (loaded.ANTHROPIC_API_KEY?.trim() ? 'anthropic' : 'mrcall')
  const selectedProvider = edits.LLM_PROVIDER || savedProvider

  const handleSave = async () => {
    if (!hasChanges || contextStale || loading) return
    setSaving(true)
    setError(null)
    setStatus({ kind: 'progress', text: 'Saving…' })
    // Gate a changed SMS_BUSINESS_ID: it must resolve to a business the
    // signed-in account can bill, or the failure only surfaces later as a
    // cryptic 400/403 when SMS actually bills it. `null` = couldn't check
    // (e.g. not signed in) → don't block; enforcement still happens at use.
    const newBid = (changes.SMS_BUSINESS_ID ?? '').trim()
    if (newBid) {
      const valid = await validateBusinessId(newBid)
      if (valid === false) {
        setError('Invalid business ID, or not one of your businesses — check it.')
        setStatus({ kind: 'error', text: 'Save failed' })
        setSaving(false)
        return
      }
    }
    try {
      const backend = await window.zylch.settings.getBackendLocation()
      if (JSON.stringify(backend) !== loadedBackend.current) {
        setContextStale(true)
        setStatus({ kind: 'error', text: 'Engine changed. Reload settings before saving.' })
        return
      }
      const res = await window.zylch.settings.update(changes)
      if (!res.ok) {
        throw new Error('settings.update returned ok=false')
      }
      setStatus({ kind: 'progress', text: 'Restarting sidecar…' })
      let restarted = false
      try {
        const r = await window.zylch.sidecar.restart()
        restarted = r.ok
      } catch {
        restarted = false
      }
      // Reload values from the (possibly new) sidecar.
      try {
        const current = await window.zylch.settings.get()
        setLoaded(current.values || {})
        setEdits({})
        setContextStale(false)
      } catch {
        // Non-fatal — the user can refresh.
      }
      setStatus({
        kind: 'success',
        text: restarted
          ? `Saved ${res.applied.length} field(s). Sidecar restarted.`
          : `Saved ${res.applied.length} field(s). Restart MrCall Desktop to apply.`
      })
    } catch (e: unknown) {
      if (isProfileLockedError(e)) {
        setError(null)
      } else {
        setError(errorMessage(e))
      }
      setStatus({ kind: 'error', text: 'Save failed' })
    } finally {
      setSaving(false)
    }
  }

  const handleDiscard = () => {
    setEdits({})
    setStatus({ kind: 'idle', text: '' })
    setError(null)
  }


  return (
    <div className="p-6 max-w-3xl mx-auto pb-24">
      <h1 className="text-2xl font-semibold mb-2">Settings</h1>
      <p className="text-sm text-brand-grey-80 mb-6">
        Edit the active profile&apos;s configuration. Secrets are masked — type a new value to
        replace, leave as <code className="text-xs bg-brand-light-grey px-1">{SECRET_PLACEHOLDER}</code> to
        keep the stored value.
      </p>

      {loading && <p role="status" className="mb-4 text-sm">Loading engine settings… Backend connection controls remain available below.</p>}
      {contextStale && <div role="alert" className="mb-4 p-3 border rounded text-sm">
        The engine connection changed or settings could not be verified. Unsaved edits remain visible, but cannot be saved to this connection.
        <button className="block mt-2 underline" onClick={() => reloadRef.current()}>{hasChanges ? 'Discard edits and reload settings' : 'Reload settings'}</button>
      </div>}
      {error && (
        <div className="mb-4 p-3 bg-brand-danger/10 border border-brand-danger/30 text-brand-danger rounded whitespace-pre-wrap">
          {error}
        </div>
      )}

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          Account
        </h2>
        <AccountCard />
      </section>

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          Company memory
        </h2>
        <MemoryCard />
      </section>

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          Backend location
        </h2>
        <BackendLocationCard key={loadedBackend.current} />
      </section>

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          Integrations
        </h2>
        <div className="space-y-3">
          <ConnectGoogleCalendar />
          <ConnectWhatsApp />
          <QontoCard />
          <StripeCard />
        </div>
      </section>

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          SMS
        </h2>
        <SMSSenderCard />
      </section>

      <section className="mb-6">
        <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
          Maintenance
        </h2>
        <MaintenanceCard />
      </section>

      {grouped.map(([group, items]) => (
        <section key={group} className="mb-6">
          <h2 className="text-sm font-semibold uppercase text-brand-grey-80 mb-3 border-b pb-1">
            {group}
          </h2>
          <div className="space-y-4">
            {group === 'LLM' && (
              <LLMProviderCard
                selectedProvider={selectedProvider}
                savedProvider={savedProvider}
                pendingBillingChange={['LLM_PROVIDER', 'ANTHROPIC_API_KEY', 'OPENROUTER_API_KEY'].some(key => key in changes)}
                onSelectCredits={() => handleChange('LLM_PROVIDER', 'mrcall')}
                refreshKey={JSON.stringify(loaded)}
              />
            )}
            {group === 'LLM' && <ModelPolicy provider={selectedProvider} values={{ ...loaded, ...edits }} snapshot={loading || contextStale ? null : loaded} onChange={handleChange} />}
            {group === 'LLM' && edits.LLM_MODEL_PRESET && edits.LLM_MODEL_PRESET !== 'custom' && <p className="text-xs text-brand-grey-80">Saving this preset replaces individual job model overrides. The billing provider stays as selected.</p>}
            {items.filter(f => !MODEL_FIELDS.has(f.key)).filter(f => f.key === 'ANTHROPIC_API_KEY' ? selectedProvider === 'anthropic' : f.key === 'OPENROUTER_API_KEY' ? selectedProvider === 'openrouter' : true).map((f) => (
              <FieldRow
                key={f.key}
                field={f}
                value={f.key === 'LLM_PROVIDER' ? selectedProvider : f.key in edits ? edits[f.key] : (loaded[f.key] ?? '')}
                onChange={(v) => handleChange(f.key, v)}
                isDirty={f.key in edits && edits[f.key] !== (loaded[f.key] ?? '')}
              />
            ))}
            {group === 'Email' && <MailboxesCard />}
          </div>
        </section>
      ))}

      <div className="fixed bottom-0 left-0 right-0 border-t bg-white/95 backdrop-blur px-6 py-3 flex items-center gap-3">
        <button
          onClick={handleSave}
          disabled={!hasChanges || saving || contextStale || loading}
          className="px-4 py-2 bg-brand-black text-white rounded disabled:bg-brand-mid-grey"
        >
          {saving ? 'Saving…' : `Save${hasChanges ? ` (${Object.keys(changes).length})` : ''}`}
        </button>
        <button
          onClick={handleDiscard}
          disabled={!hasChanges || saving || contextStale || loading}
          className="px-4 py-2 border rounded text-brand-grey-80 disabled:text-brand-mid-grey"
        >
          Discard changes
        </button>
        {status.kind !== 'idle' && (
          <span
            className={
              'text-sm ' +
              (status.kind === 'success'
                ? 'text-brand-blue'
                : status.kind === 'error'
                  ? 'text-brand-danger'
                  : 'text-brand-grey-80')
            }
          >
            {status.text}
          </span>
        )}
      </div>
    </div>
  )
}

// Saved billing is separate from pending provider edits. Provider changes
// preserve keys; account/connection changes invalidate in-flight balance reads.

interface BalancePayload {
  balance_credits: number
  balance_micro_usd: number
  balance_usd: number
  granularity_micro_usd?: number
  estimate_messages_remaining?: number
}

// Renderer doesn't know the active business_id (the engine resolves it
// from the Firebase JWT server-side). Bare /plan lets the dashboard
// pick up the business from the user's auth state.
const TOPUP_URL = 'https://dashboard.mrcall.ai/plan'

// ─── Backend location card (Local stdio vs Remote WebSocket) ─────────
//
// Cross-machine transport, Phase 2. Mirrors the LLMProviderCard radio
// pattern. The choice is PER-INSTALLATION (this machine), persisted
// machine-global in ~/.zylch/backend-config.json — NOT in the profile
// .env. Local (default) spawns the on-device sidecar exactly as today;
// Remote connects to `zylch -p <uid> serve --ws HOST:PORT` running on
// another machine, authenticating with the window's Firebase token.
//
// Applying a change requires re-establishing the transport, so this card
// owns its own Apply button that writes the config and then restarts the
// window's client (`sidecar.restart()` re-reads the config and builds the
// matching transport).
// SMS sender (SMS_FROM) — the alphanumeric "from" shown to recipients when
// the assistant sends an SMS. It's a per-business StarChat variable (same one
// the dashboard configures + the post-call SMS uses), so this card reads/writes
// it through the engine RPC -> mrcall-agent -> StarChat, NOT the profile .env.
// Schema fields the generic FieldRow must NOT render. MEMORY_KEY is the
// company memory key: a capability that must stay visible and copyable, and
// whose only write path is the join gesture — a masked, editable password
// field would let a typed key bypass validation and the join echo. It gets a
// card of its own (Settings memory card), never a FieldRow.
const HIDDEN_SETTINGS_KEYS: ReadonlySet<string> = new Set(['MEMORY_KEY'])

function SMSSenderCard(): JSX.Element {
  const [saved, setSaved] = useState('')
  const [sender, setSender] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const r = await window.zylch.sms.getSender()
        if (cancelled) return
        // Loading the current sender is best-effort. If the RPC/endpoint
        // isn't reachable or the token isn't ready, just show an empty
        // editable field — don't shout. The real "not configured" signal
        // is the 409 at send time; an actual save failure is surfaced on
        // the explicit Save action below. (Mario 2026-06-16.)
        const current = 'error' in r ? '' : (r.sender ?? '')
        setSaved(current)
        setSender(current)
      } catch {
        if (!cancelled) {
          setSaved('')
          setSender('')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const isDirty = sender !== saved
  const isValid = sender.trim().length >= 1 && sender.length <= 11

  const handleSave = async (): Promise<void> => {
    if (!isDirty || !isValid) return
    setSaving(true)
    setMsg({ kind: 'idle', text: '' })
    try {
      const r = await window.zylch.sms.setSender(sender.trim())
      if ('error' in r) {
        setMsg({ kind: 'err', text: 'Sign-in expired — sign in again.' })
        return
      }
      setSaved(r.sender)
      setSender(r.sender)
      setMsg({ kind: 'ok', text: 'SMS sender saved.' })
    } catch (e) {
      setMsg({ kind: 'err', text: errorMessage(e) })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg p-4 space-y-3">
      <div>
        <div className="text-sm font-semibold text-brand-black">SMS sender</div>
        <p className="text-xs text-brand-grey-80 mt-0.5">
          The name shown as the sender when you send an SMS (max 11 characters).
          One-way: recipients can&apos;t reply. Leave it set and the assistant can
          text contacts from chat.
        </p>
      </div>
      {loading ? (
        <div className="text-xs text-brand-grey-80">Loading…</div>
      ) : (
        <>
          <label className="block">
            <span className="flex items-center justify-between text-xs font-medium text-brand-grey-80 mb-1">
              <span>Sender ID</span>
              <span className="font-mono text-[10px] text-brand-mid-grey">{sender.length}/11</span>
            </span>
            <input
              type="text"
              value={sender}
              maxLength={11}
              onChange={(e) => {
                setSender(e.target.value.slice(0, 11))
                setMsg({ kind: 'idle', text: '' })
              }}
              placeholder="e.g. MrCall"
              className={
                'w-full px-3 py-2 border rounded text-sm focus:outline-none focus:ring-2 ' +
                (isDirty && !isValid
                  ? 'border-brand-danger bg-brand-danger/5 focus:ring-brand-danger/50'
                  : 'border-brand-mid-grey focus:ring-brand-mid-grey')
              }
            />
          </label>
          {msg.kind !== 'idle' && (
            <div
              className={
                'text-xs ' + (msg.kind === 'ok' ? 'text-brand-blue' : 'text-brand-danger')
              }
            >
              {msg.text}
            </div>
          )}
          <div className="flex items-center gap-3 pt-1">
            <button
              onClick={() => void handleSave()}
              disabled={!isDirty || !isValid || saving}
              className="px-3 py-1.5 text-xs bg-brand-black text-white rounded disabled:bg-brand-mid-grey"
            >
              {saving ? 'Saving…' : 'Save'}
            </button>
            {isDirty && (
              <button
                onClick={() => {
                  setSender(saved)
                  setMsg({ kind: 'idle', text: '' })
                }}
                disabled={saving}
                className="px-3 py-1.5 text-xs border rounded text-brand-grey-80 hover:bg-brand-light-grey disabled:opacity-50"
              >
                Discard
              </button>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function BackendLocationCard(): JSX.Element {
  const signedIn = !!auth.currentUser
  const [loading, setLoading] = useState(true)
  // The persisted state (what's actually live after the last apply).
  const [savedLocation, setSavedLocation] = useState<'local' | 'remote'>('local')
  const [savedUrl, setSavedUrl] = useState('')
  // The in-progress edits.
  const [location, setLocation] = useState<'local' | 'remote'>('local')
  const [url, setUrl] = useState('')
  const [applying, setApplying] = useState(false)
  const [applyMsg, setApplyMsg] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })
  const [testMsg, setTestMsg] = useState<{ kind: 'idle' | 'ok' | 'err' | 'busy'; text: string }>(
    { kind: 'idle', text: '' }
  )

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const cfg = await window.zylch.settings.getBackendLocation()
        if (cancelled) return
        setSavedLocation(cfg.location)
        setSavedUrl(cfg.url ?? '')
        setLocation(cfg.location)
        setUrl(cfg.url ?? '')
      } catch {
        /* fall back to local defaults already in state */
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const urlValid = location === 'local' || /^wss?:\/\/.+/i.test(url.trim())
  const dirty = location !== savedLocation || (location === 'remote' && url.trim() !== savedUrl)

  const handleTest = async (): Promise<void> => {
    const u = url.trim()
    if (!/^wss?:\/\/.+/i.test(u)) {
      setTestMsg({ kind: 'err', text: 'Enter a ws:// or wss:// URL first.' })
      return
    }
    setTestMsg({ kind: 'busy', text: 'Testing…' })
    try {
      const r = await window.zylch.settings.testBackendConnection(u)
      if (r.ok) {
        setTestMsg({
          kind: 'ok',
          text: r.signedIn
            ? `Connected as ${r.email || r.uid || 'unknown'}.`
            : 'Connected, but the engine reports no active session.'
        })
      } else {
        setTestMsg({ kind: 'err', text: `${r.message} (${r.code})` })
      }
    } catch (e) {
      setTestMsg({ kind: 'err', text: errorMessage(e) })
    }
  }

  const handleApply = async (): Promise<void> => {
    setApplying(true)
    setApplyMsg({ kind: 'idle', text: '' })
    try {
      const r = await window.zylch.settings.setBackendLocation(
        location,
        location === 'remote' ? url.trim() : undefined
      )
      if (!r.ok) {
        setApplyMsg({ kind: 'err', text: 'Failed to save backend location.' })
        return
      }
      setSavedLocation(location)
      setSavedUrl(location === 'remote' ? url.trim() : '')
      // Re-establish the transport: restart() re-reads backend-config.json
      // and builds the matching client (stdio ↔ ws).
      setApplyMsg({ kind: 'idle', text: 'Reconnecting…' })
      try {
        await window.zylch.sidecar.restart()
      } catch {
        /* the restart banner / next RPC will surface failures */
      }
      setApplyMsg({
        kind: 'ok',
        text:
          location === 'remote'
            ? 'Saved. Reconnecting to the remote engine…'
            : 'Saved. Restarting the local engine…'
      })
    } catch (e) {
      setApplyMsg({ kind: 'err', text: errorMessage(e) })
    } finally {
      setApplying(false)
    }
  }

  if (loading) {
    return (
      <div className="bg-white border border-brand-mid-grey rounded-lg p-4">
        <div className="text-xs text-brand-grey-80">Loading…</div>
      </div>
    )
  }

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg p-4 space-y-3">
      <div className="text-xs font-medium text-brand-grey-80">Where does the engine run?</div>

      <label className="flex items-start gap-2 cursor-pointer">
        <input
          type="radio"
          name="backend-location"
          checked={location === 'local'}
          onChange={() => setLocation('local')}
          className="mt-0.5"
        />
        <span className="text-sm text-brand-black">
          <strong>Local</strong> <span className="text-brand-grey-80">(default)</span>
          <div className="text-xs text-brand-grey-80 mt-0.5">
            The engine runs on this machine. Your data never leaves the device.
          </div>
        </span>
      </label>

      <label className="flex items-start gap-2 cursor-pointer">
        <input
          type="radio"
          name="backend-location"
          checked={location === 'remote'}
          onChange={() => setLocation('remote')}
          className="mt-0.5"
        />
        <span className="text-sm text-brand-black flex-1">
          <strong>Remote</strong>{' '}
          <span className="text-brand-grey-80 font-mono text-[11px]">(wss://…)</span>
          <div className="text-xs text-brand-grey-80 mt-0.5">
            Connect to an engine running on another machine
            (<code className="text-[11px]">zylch -p &lt;uid&gt; serve --ws HOST:PORT</code>).
            Authenticated with your signed-in MrCall account.
          </div>
        </span>
      </label>

      {location === 'remote' && (
        <div className="mt-2 border-t pt-3 space-y-2">
          <label className="block text-xs font-medium text-brand-grey-80">
            Backend URL
            <input
              type="text"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value)
                setTestMsg({ kind: 'idle', text: '' })
              }}
              placeholder="wss://desktop.mrcall.ai  (or ws://127.0.0.1:5174 for a local test)"
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              className={
                'mt-1 w-full px-3 py-2 border rounded text-sm font-mono focus:outline-none focus:ring-2 focus:ring-brand-mid-grey ' +
                (url.trim() && !urlValid
                  ? 'border-brand-danger bg-brand-danger/5'
                  : 'border-brand-mid-grey')
              }
            />
          </label>
          {url.trim() && !urlValid && (
            <div className="text-xs text-brand-danger">URL must start with ws:// or wss://</div>
          )}
          {!signedIn && (
            <div className="text-xs text-brand-danger">
              Sign in first — the remote engine authenticates with your MrCall account.
            </div>
          )}
          <div className="flex items-center gap-3 text-xs">
            <button
              type="button"
              onClick={() => void handleTest()}
              disabled={!urlValid || !signedIn || testMsg.kind === 'busy'}
              className="px-3 py-1.5 border rounded text-brand-grey-80 hover:bg-brand-light-grey disabled:opacity-50"
            >
              {testMsg.kind === 'busy' ? 'Testing…' : 'Test connection'}
            </button>
            {testMsg.kind !== 'idle' && (
              <span
                className={
                  testMsg.kind === 'ok'
                    ? 'text-brand-blue'
                    : testMsg.kind === 'err'
                      ? 'text-brand-danger'
                      : 'text-brand-grey-80'
                }
              >
                {testMsg.text}
              </span>
            )}
          </div>
        </div>
      )}

      <div className="border-t pt-3 flex items-center gap-3">
        <button
          type="button"
          onClick={() => void handleApply()}
          disabled={!dirty || applying || (location === 'remote' && (!urlValid || !signedIn))}
          className="px-4 py-2 bg-brand-black text-white rounded text-sm disabled:bg-brand-mid-grey"
        >
          {applying ? 'Applying…' : 'Apply & reconnect'}
        </button>
        {applyMsg.kind !== 'idle' && applyMsg.text && (
          <span
            className={
              'text-sm ' +
              (applyMsg.kind === 'ok'
                ? 'text-brand-blue'
                : applyMsg.kind === 'err'
                  ? 'text-brand-danger'
                  : 'text-brand-grey-80')
            }
          >
            {applyMsg.text}
          </span>
        )}
        {!dirty && savedLocation === 'remote' && (
          <span className="text-xs text-brand-grey-80 font-mono">Active: {savedUrl}</span>
        )}
      </div>
    </div>
  )
}

function LLMProviderCard({ selectedProvider, savedProvider, pendingBillingChange, onSelectCredits, refreshKey }: {
  selectedProvider: string
  savedProvider: string
  pendingBillingChange: boolean
  onSelectCredits: () => void
  refreshKey: string
}): JSX.Element {
  const signedIn = !!auth.currentUser
  const isCredits = savedProvider === 'mrcall'
  const providerName = (provider: string): string => provider === 'mrcall' ? 'MrCall credits' : provider === 'openrouter' ? 'OpenRouter API key' : 'Anthropic API key'
  const [topupError, setTopupError] = useState<string | null>(null)

  const [balance, setBalance] = useState<BalancePayload | null>(null)
  const [balanceErr, setBalanceErr] = useState<string | null>(null)
  const [balanceLoading, setBalanceLoading] = useState(false)

  const balanceGeneration = useRef(0)
  const balanceRequest = useRef(0)
  const refreshBalance = async (): Promise<void> => {
    if (!signedIn || !isCredits) return
    const epoch = balanceGeneration.current
    const request = ++balanceRequest.current
    const current = (): boolean => epoch === balanceGeneration.current && request === balanceRequest.current
    setBalanceLoading(true); setBalance(null); setBalanceErr(null)
    try {
      if (!await ensureEngineSession()) throw new Error('Session not yet established. Sign in again or wait a moment.')
      if (!current()) return
      let result = await window.zylch.account.balance()
      if (!current()) return
      if ('error' in result && result.error === 'auth_expired') {
        const recovered = await ensureEngineSession()
        if (!current()) return
        if (!recovered) throw new Error('Session expired. Sign in again.')
        result = await window.zylch.account.balance()
      }
      if (!current()) return
      if ('balance_credits' in result) setBalance(result)
      else throw new Error('Balance could not be verified. Sign in again.')
    } catch (cause) { if (current()) setBalanceErr(errorMessage(cause)) }
    finally { if (current()) setBalanceLoading(false) }
  }
  useEffect(() => {
    balanceGeneration.current++
    setBalance(null); setBalanceErr(null); setTopupError(null)
    if (isCredits && signedIn) void refreshBalance()
    const focus = (): void => { void refreshBalance() }
    window.addEventListener('focus', focus)
    const off = window.zylch.onSidecarStatus(status => {
      balanceGeneration.current++; balanceRequest.current++
      setBalance(null); setBalanceErr(null); setBalanceLoading(false)
      if (status.alive && status.ready) void refreshBalance()
    })
    return () => { balanceGeneration.current++; window.removeEventListener('focus', focus); off() }
  }, [isCredits, signedIn, refreshKey])

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg p-4 space-y-3">
      <div className="text-xs font-medium text-brand-grey-80">Saved billing mode</div>
      {pendingBillingChange && <div role="status" className="rounded border border-brand-orange/40 bg-brand-orange/10 p-3 text-sm">
        Unsaved billing change: {providerName(selectedProvider)}. Click Save below to apply it. Until then, the engine uses {providerName(savedProvider)}.
      </div>}
      {isCredits ? (
        <div className="text-sm text-brand-black">
          <strong>MrCall credits</strong> (Firebase signin)
          <div className="text-xs text-brand-grey-80 mt-0.5">
            Engine AI calls use your MrCall credit balance. Your Codex or Claude Code subscription is separate.
          </div>
          {!signedIn && (
            <div className="text-xs text-brand-danger mt-1">
              Sign in with Firebase to actually make calls.
            </div>
          )}
        </div>
      ) : (
        <div className="text-sm text-brand-black">
          <strong>{providerName(savedProvider)}</strong>
          <div className="text-xs text-brand-grey-80 mt-0.5">
            Calls use your selected provider account. No MrCall credits consumed.
          </div>
          <button
            type="button"
            onClick={onSelectCredits}
            disabled={selectedProvider === 'mrcall'}
            className="mt-2 text-xs text-brand-grey-80 underline hover:text-brand-black"
            title="Select MrCall credits; applies when you save"
          >
            Switch to MrCall credits
          </button>
        </div>
      )}

      <DailyBudget key={refreshKey} />
      {topupError && <p role="alert" className="text-sm text-brand-danger">{topupError}</p>}
      {isCredits && signedIn && (
        <div className="mt-2 border-t pt-3 space-y-2">
          {balanceLoading && <div className="text-xs text-brand-grey-80">Loading balance…</div>}
          {balanceErr && (
            <div className="text-xs text-brand-danger">Balance: {balanceErr}</div>
          )}
          {balance && !balanceLoading && (
            <div className="text-xs">
              <span className="text-brand-grey-80">Balance: </span>
              <span className="font-medium text-brand-black">
                {balance.balance_credits.toLocaleString()} credits
              </span>
              <span className="text-brand-grey-80">
                {' '}
                (~${balance.balance_usd.toFixed(2)})
              </span>
              {typeof balance.estimate_messages_remaining === 'number' && (
                <span className="text-brand-grey-80">
                  {' '}
                  · ~{balance.estimate_messages_remaining} messages left
                </span>
              )}
            </div>
          )}
          <div className="flex items-center gap-3 text-xs">
            <button
              type="button"
              onClick={async () => {
                setTopupError(null)
                try {
                  const result = await window.zylch.shell.openExternal(TOPUP_URL)
                  if (!result.ok) setTopupError('Could not open the top-up page. Please try again.')
                } catch { setTopupError('Could not open the top-up page. Please try again.') }
              }}
              className="text-brand-blue underline hover:no-underline"
            >
              Top up credits
            </button>
            <button
              type="button"
              onClick={() => void refreshBalance()}
              disabled={balanceLoading}
              className="text-brand-grey-80 underline hover:no-underline disabled:opacity-50"
            >
              Refresh
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function MaintenanceCard(): JSX.Element {
  // Two on-demand sweeps that mirror the automatic post-/update path.
  // Independent state for each so a slow reconsolidation doesn't hide
  // the result of a fast dedup, and vice versa.
  const [dedupBusy, setDedupBusy] = React.useState(false)
  const [memBusy, setMemBusy] = React.useState(false)
  const [dedupResult, setDedupResult] = React.useState<string | null>(null)
  const [memResult, setMemResult] = React.useState<string | null>(null)

  const runDedup = async (): Promise<void> => {
    setDedupBusy(true)
    setDedupResult(null)
    try {
      const r = await window.zylch.tasks.dedupNow()
      if (r.no_llm) {
        setDedupResult('No LLM transport configured. Sign in or paste an Anthropic key.')
        return
      }
      const parts: string[] = []
      parts.push(`Examined ${r.clusters_examined} cluster(s)`)
      if (r.tasks_closed > 0) {
        parts.push(`closed ${r.tasks_closed} duplicate(s) across ${r.clusters_with_dups} group(s)`)
      } else {
        parts.push('no duplicates found')
      }
      if (r.skipped_oversize > 0) {
        parts.push(`${r.skipped_oversize} oversize cluster(s) skipped`)
      }
      if (r.skipped_recently_reopened > 0) {
        parts.push(`${r.skipped_recently_reopened} reopened-recently protected`)
      }
      setDedupResult(parts.join(' · '))
    } catch (e) {
      setDedupResult(`Failed: ${(e as Error).message}`)
    } finally {
      setDedupBusy(false)
    }
  }

  const runReconsolidate = async (): Promise<void> => {
    setMemBusy(true)
    setMemResult(null)
    try {
      const r = await window.zylch.memory.reconsolidateNow()
      if (!r.ok) {
        setMemResult(`Failed: ${r.error || 'unknown error'}`)
        return
      }
      if (r.no_llm) {
        setMemResult('No LLM transport configured. Sign in or paste an Anthropic key.')
        return
      }
      if (r.skipped) {
        // One sweep per company: another engine on the same memory holds
        // the lock. Not a failure and not "nothing found" — say which.
        setMemResult(
          "Another engine is reconsolidating this company's memory right now — nothing to do here."
        )
        return
      }
      const parts: string[] = []
      parts.push(`Examined ${r.blobs_examined ?? 0} blob(s) across ${r.groups_examined ?? 0} group(s)`)
      if ((r.blobs_merged ?? 0) > 0) {
        parts.push(`merged ${r.blobs_merged}`)
      } else {
        parts.push('no merges')
      }
      if ((r.blobs_kept_distinct ?? 0) > 0) {
        parts.push(`${r.blobs_kept_distinct} kept as distinct entities`)
      }
      if (r.pair_cap_hit) {
        parts.push('per-call cap hit — re-run to continue')
      }
      setMemResult(parts.join(' · '))
    } catch (e) {
      setMemResult(`Failed: ${(e as Error).message}`)
    } finally {
      setMemBusy(false)
    }
  }

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg shadow-sm p-4 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1">
          <div className="text-sm font-semibold text-brand-black">Clean up tasks</div>
          <p className="text-xs text-brand-grey-80 mt-1">
            Find duplicate open tasks (same contact or shared memory blobs) and merge them.
            Runs the same sweep that fires at the end of every <code>Update</code>.
          </p>
          {dedupResult && (
            <div className="text-xs text-brand-grey-80 mt-2 bg-brand-light-grey/50 rounded p-2">
              {dedupResult}
            </div>
          )}
        </div>
        <button
          onClick={runDedup}
          disabled={dedupBusy}
          className="px-3 py-1.5 text-xs border rounded text-brand-grey-80 hover:bg-brand-light-grey disabled:opacity-50 shrink-0"
        >
          {dedupBusy ? 'Running…' : 'Clean up'}
        </button>
      </div>

      <div className="border-t pt-4 flex items-start justify-between gap-3">
        <div className="flex-1">
          <div className="text-sm font-semibold text-brand-black">Reconsolidate memory</div>
          <p className="text-xs text-brand-grey-80 mt-1">
            Merge duplicate entity blobs (e.g. multiple records for the same person extracted
            from different emails). Walks the local memory namespace and asks the LLM to merge
            same-named entities.
          </p>
          {memResult && (
            <div className="text-xs text-brand-grey-80 mt-2 bg-brand-light-grey/50 rounded p-2">
              {memResult}
            </div>
          )}
        </div>
        <button
          onClick={runReconsolidate}
          disabled={memBusy}
          className="px-3 py-1.5 text-xs border rounded text-brand-grey-80 hover:bg-brand-light-grey disabled:opacity-50 shrink-0"
        >
          {memBusy ? 'Running…' : 'Reconsolidate'}
        </button>
      </div>
    </div>
  )
}

function MemoryCard(): JSX.Element {
  // The company memory key — a capability: accounts sharing it share one
  // company memory. Shown in clear with a copy control, laid out like the
  // account card's uid row, never as a masked password field: its holder
  // hands it to colleagues, who paste it at account creation or below.
  // Read back through settings.get_secret (settings.get masks it), and
  // written ONLY through memory.join: the engine refuses it in
  // settings.update, because a join merges and rebinds while a plain
  // save would just point the engine at another store.
  const [key, setKey] = useState<string>('')
  const [status, setStatus] = useState<{
    available: boolean
    reason: string
    self_notion?: string | null
    blob_count?: number
    contributors?: string[]
  } | null>(null)
  const [copied, setCopied] = useState(false)
  const [joinKey, setJoinKey] = useState('')
  const [echo, setEcho] = useState<{
    kind: 'idle' | 'busy' | 'ok' | 'err'
    text: string
    exists?: boolean
  }>({ kind: 'idle', text: '' })
  const [joining, setJoining] = useState(false)
  const [joinMsg, setJoinMsg] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })

  const refresh = async (): Promise<void> => {
    try {
      const [s, secret] = await Promise.all([
        window.zylch.memory.status(),
        window.zylch.settings.getSecret('MEMORY_KEY')
      ])
      setStatus(s)
      setKey(secret.value || '')
    } catch (e) {
      setStatus({ available: false, reason: errorMessage(e) })
    }
  }

  useEffect(() => {
    void refresh()
  }, [])

  const copyKey = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(key)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* ignore — some platforms gate clipboard without user gesture */
    }
  }

  const handleTest = async (): Promise<void> => {
    const k = joinKey.trim()
    if (!k) {
      setEcho({ kind: 'err', text: 'Paste a memory key first.' })
      return
    }
    setEcho({ kind: 'busy', text: 'Looking up…' })
    setJoinMsg({ kind: 'idle', text: '' })
    try {
      const r = await window.zylch.memory.joinPreview(k)
      if (!r.well_formed) {
        setEcho({ kind: 'err', text: `Not a memory key: ${r.reason}.`, exists: false })
        return
      }
      if (!r.exists) {
        setEcho({
          kind: 'err',
          text: 'No company memory exists for this key on this engine. Check it with whoever gave it to you.',
          exists: false
        })
        return
      }
      const who = (r.contributors || []).length
      setEcho({
        kind: 'ok',
        exists: true,
        text: `${r.self_notion ? `“${r.self_notion}”` : 'Company self-notion not set'} · ${
          r.blob_count ?? 0
        } memory entries · ${who} contributing account${who === 1 ? '' : 's'}`
      })
    } catch (e) {
      setEcho({ kind: 'err', text: errorMessage(e) })
    }
  }

  const handleJoin = async (): Promise<void> => {
    setJoining(true)
    window.dispatchEvent(new Event('mrcall:company-changing'))
    setJoinMsg({ kind: 'idle', text: '' })
    try {
      const r = await window.zylch.memory.join(joinKey.trim())
      if (!r.ok) {
        setJoinMsg({ kind: 'err', text: r.reason || 'Join refused.' })
        return
      }
      const merged = r.merged || {}
      setJoinMsg({
        kind: 'ok',
        text: r.already
          ? 'Already on this memory.'
          : `Joined. Merged ${merged.blobs ?? 0} entries${
              merged.facts_converged ? `, ${merged.facts_converged} fact(s) converged` : ''
            }.`
      })
      setJoinKey('')
      setEcho({ kind: 'idle', text: '' })
      await refresh()
    } catch (e) {
      setJoinMsg({ kind: 'err', text: errorMessage(e) })
    } finally {
      window.dispatchEvent(new Event('mrcall:company-changed'))
      window.dispatchEvent(new Event('mrcall:qonto-changed'))
      setJoining(false)
    }
  }

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg shadow-sm p-4 space-y-4">
      <div>
        <div className="text-sm font-semibold text-brand-black">Company memory key</div>
        <p className="text-xs text-brand-grey-80 mt-1">
          Every account that holds this key shares one company memory. To share yours, copy it
          and send it to a colleague the way you would a Wi-Fi password; they paste it when they
          create their account, or below.
        </p>
        <div className="mt-2 flex items-center gap-2">
          <code className="text-xs text-brand-grey-80 font-mono select-all break-all">
            {key || '—'}
          </code>
          {key && (
            <button
              type="button"
              onClick={copyKey}
              className="px-2 py-1 text-xs border rounded text-brand-grey-80 hover:text-brand-black shrink-0"
            >
              {copied ? 'Copied' : 'Copy'}
            </button>
          )}
        </div>
        {status && (
          <p className={`text-xs mt-2 ${status.available ? 'text-brand-grey-80' : 'text-brand-danger'}`}>
            {status.available
              ? `${status.self_notion ? `“${status.self_notion}” · ` : ''}${status.blob_count ?? 0} memory entries · ${
                  (status.contributors || []).length
                } contributing account${(status.contributors || []).length === 1 ? '' : 's'}`
              : `Memory unavailable: ${status.reason}`}
          </p>
        )}
      </div>

      <div className="border-t pt-3">
        <div className="text-xs font-semibold text-brand-black">Join another company memory</div>
        <p className="text-xs text-brand-grey-80 mt-1">
          Paste a colleague's key. You will see whose memory it is and how big it is before
          anything changes; joining merges what this account already knows into it.
        </p>
        <div className="mt-2 flex items-center gap-2">
          <input
            type="text"
            value={joinKey}
            onChange={(e) => {
              setJoinKey(e.target.value)
              setEcho({ kind: 'idle', text: '' })
            }}
            placeholder="Memory key"
            spellCheck={false}
            className="flex-1 text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
          />
          <button
            type="button"
            onClick={handleTest}
            disabled={!joinKey.trim() || echo.kind === 'busy' || joining}
            className="px-2 py-1 text-xs border rounded text-brand-grey-80 hover:text-brand-black disabled:opacity-50"
          >
            Test
          </button>
          <button
            type="button"
            onClick={handleJoin}
            disabled={echo.kind !== 'ok' || !echo.exists || joining}
            className="px-3 py-1 text-xs bg-brand-black text-white rounded disabled:bg-brand-mid-grey"
          >
            {joining ? 'Joining…' : 'Join'}
          </button>
        </div>
        {echo.text && (
          <p className={`text-xs mt-2 ${echo.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80'}`}>
            {echo.text}
          </p>
        )}
        {joinMsg.text && (
          <p className={`text-xs mt-2 ${joinMsg.kind === 'err' ? 'text-brand-danger' : 'text-brand-success'}`}>
            {joinMsg.text}
          </p>
        )}
      </div>
    </div>
  )
}

// ─── Mailboxes ─────────────────────────────────────────────────────
// Additional IMAP mailboxes next to the primary (the sign-up address,
// whose EMAIL_* fields stay in the schema form above). Own state, own
// RPCs, no shared Save bar: every gesture is one `mailboxes.*` call and
// every refusal is an answer with a `status`, shown inline. The
// password is typed into a masked field, sent once to test/add/update,
// and never stored, echoed or logged on this side.

const MAILBOX_STATUS_LABEL: Record<MailboxStatus, string> = {
  ok: 'Connection OK',
  auth: 'Login refused',
  unreachable: 'Server unreachable',
  tls: 'TLS error',
  folder: 'Folder cannot be opened',
  invalid: 'Not a valid mailbox',
  duplicate: 'Already configured',
  secret: 'Password could not be stored',
  unknown: 'Mailbox not found',
  primary: 'Primary mailbox'
}

function mailboxStatusText(status: string, message?: string): string {
  const label = MAILBOX_STATUS_LABEL[status as MailboxStatus] ?? status
  return message ? `${label}: ${message}` : label
}

/** Sends a port only when the field holds a number; an empty field
 *  leaves the engine's default in place. */
function portValue(raw: string): number | undefined {
  const trimmed = raw.trim()
  if (!trimmed) return undefined
  const n = Number(trimmed)
  return Number.isInteger(n) && n > 0 ? n : undefined
}

function formatSyncTime(iso: string | null): string {
  if (!iso) return 'never'
  const d = new Date(iso)
  return isNaN(d.getTime()) ? iso : d.toLocaleString()
}

const CUSTOM_PRESET = 'custom'

interface MailboxForm {
  preset: string
  address: string
  password: string
  imap_host: string
  imap_port: string
  smtp_host: string
  smtp_port: string
}

const EMPTY_MAILBOX_FORM: MailboxForm = {
  preset: CUSTOM_PRESET,
  address: '',
  password: '',
  imap_host: '',
  imap_port: '',
  smtp_host: '',
  smtp_port: ''
}

function MailboxesCard(): JSX.Element {
  const [mailboxes, setMailboxes] = useState<Mailbox[] | null>(null)
  const [presets, setPresets] = useState<MailboxPreset[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)

  // Add form. `tested` is true only after `mailboxes.test` answered ok
  // for the values currently in the form; any edit clears it, and Save
  // stays disabled until the next successful test.
  const [addOpen, setAddOpen] = useState(false)
  const [form, setForm] = useState<MailboxForm>(EMPTY_MAILBOX_FORM)
  const [test, setTest] = useState<{ kind: 'idle' | 'busy' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })
  const [tested, setTested] = useState(false)
  // Bumped on every edit and every test: a test answer older than the
  // latest edit is ignored, so an edited form never inherits an ok.
  const testRequest = useRef(0)
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })

  // Edit / remove of one row at a time.
  const [editingId, setEditingId] = useState<string | null>(null)
  const [edit, setEdit] = useState<Omit<MailboxForm, 'preset' | 'address'>>({
    password: '',
    imap_host: '',
    imap_port: '',
    smtp_host: '',
    smtp_port: ''
  })
  const [editBusy, setEditBusy] = useState(false)
  const [editMsg, setEditMsg] = useState<{ kind: 'idle' | 'ok' | 'err'; text: string }>({
    kind: 'idle',
    text: ''
  })
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null)
  const [removeBusy, setRemoveBusy] = useState(false)
  const [rowMsg, setRowMsg] = useState<{ id: string; kind: 'ok' | 'err'; text: string } | null>(
    null
  )

  // Answers from a previous engine (restart, backend switch) are dropped:
  // every refresh bumps the generation and only the latest one lands.
  const generation = useRef(0)
  const contextEpoch = useRef(0)
  const refresh = async (): Promise<void> => {
    const request = ++generation.current
    try {
      const r = await window.zylch.mailboxes.list()
      if (request !== generation.current) return
      setMailboxes(Array.isArray(r.mailboxes) ? r.mailboxes : [])
      setLoadError(null)
    } catch (e) {
      if (request !== generation.current) return
      const message = errorMessage(e)
      setLoadError(/method.*not found|-32601|unknown method/i.test(message)
        ? 'This engine does not support additional mailboxes. Update the connected engine, then reconnect.'
        : message)
      setMailboxes([])
    }
  }
  const loadPresets = (): void => {
    const request = generation.current
    window.zylch.mailboxes
      .presets()
      .then((r) => {
        if (request === generation.current) setPresets(Array.isArray(r.presets) ? r.presets : [])
      })
      .catch(() => {
        if (request === generation.current) setPresets([])
      })
  }
  // Tells the Email view (always mounted) to re-read the list.
  const announceChange = (): void => {
    window.dispatchEvent(new Event(MAILBOXES_CHANGED_EVENT))
  }

  useEffect(() => {
    void refresh()
    loadPresets()
    const invalidate = (): void => {
      contextEpoch.current++
      generation.current++
      testRequest.current++
      setMailboxes(null)
      setPresets([])
      setLoadError(null)
      setForm(EMPTY_MAILBOX_FORM)
      setEdit({ password: '', imap_host: '', imap_port: '', smtp_host: '', smtp_port: '' })
      setAddOpen(false)
      setEditingId(null)
      setConfirmRemoveId(null)
      setTested(false)
      setTest({ kind: 'idle', text: '' })
      setSaveMsg({ kind: 'idle', text: '' })
      setEditMsg({ kind: 'idle', text: '' })
      setRowMsg(null)
      setSaving(false)
      setEditBusy(false)
      setRemoveBusy(false)
    }
    const offInvalidated = onAuthSessionInvalidated(invalidate)
    let uid = auth.currentUser?.uid
    const offAuth = onAuthStateChanged(auth, user => {
      if (uid !== user?.uid) {
        uid = user?.uid
        invalidate()
      }
    })
    const off = window.zylch.onSidecarStatus((status) => {
      invalidate()
      if (!status.alive || !status.ready) {
        setMailboxes(null)
        return
      }
      setEditingId(null)
      setConfirmRemoveId(null)
      setRowMsg(null)
      void refresh()
      loadPresets()
    })
    return () => {
      contextEpoch.current++
      generation.current++
      testRequest.current++
      offInvalidated()
      offAuth()
      off()
    }
  }, [])

  const selectedPreset = presets.find((p) => p.id === form.preset) ?? null
  const passwordLabel = selectedPreset?.password_label || 'Password'

  const setFormField = (key: keyof MailboxForm, value: string): void => {
    testRequest.current++
    setForm((prev) => ({ ...prev, [key]: value }))
    setTested(false)
    setTest({ kind: 'idle', text: '' })
    setSaveMsg({ kind: 'idle', text: '' })
  }

  const applyPreset = (id: string): void => {
    const preset = presets.find((p) => p.id === id)
    setForm((prev) => ({
      ...prev,
      preset: id,
      imap_host: preset?.imap_host ?? prev.imap_host,
      imap_port: preset?.imap_port != null ? String(preset.imap_port) : prev.imap_port,
      smtp_host: preset?.smtp_host ?? prev.smtp_host,
      smtp_port: preset?.smtp_port != null ? String(preset.smtp_port) : prev.smtp_port
    }))
    testRequest.current++
    setTested(false)
    setTest({ kind: 'idle', text: '' })
    setSaveMsg({ kind: 'idle', text: '' })
  }

  // Typing an address whose domain a preset covers selects that preset
  // while the user has not picked one; the hosts stay editable.
  const onAddressChange = (value: string): void => {
    setFormField('address', value)
    if (form.preset !== CUSTOM_PRESET) return
    const domain = value.split('@')[1]?.trim().toLowerCase()
    if (!domain) return
    const match = presets.find((p) => p.domains.includes(domain))
    if (match) applyPreset(match.id)
  }

  const formParams = (): {
    address: string
    password: string
    imap_host?: string
    imap_port?: number
    smtp_host?: string
    smtp_port?: number
  } => ({
    address: form.address.trim(),
    password: form.password,
    imap_host: form.imap_host.trim() || undefined,
    imap_port: portValue(form.imap_port),
    smtp_host: form.smtp_host.trim() || undefined,
    smtp_port: portValue(form.smtp_port)
  })

  const canTest =
    form.address.includes('@') && form.password.length > 0 && test.kind !== 'busy' && !saving

  const handleTest = async (): Promise<void> => {
    const request = ++testRequest.current
    setTest({ kind: 'busy', text: 'Connecting…' })
    setTested(false)
    try {
      const r = await window.zylch.mailboxes.test(formParams())
      if (request !== testRequest.current) return
      setTest({ kind: r.ok ? 'ok' : 'err', text: mailboxStatusText(r.status, r.message) })
      setTested(r.ok)
    } catch (e) {
      if (request !== testRequest.current) return
      setTest({ kind: 'err', text: errorMessage(e) })
    }
  }

  const handleAdd = async (): Promise<void> => {
    const epoch = contextEpoch.current
    setSaving(true)
    setSaveMsg({ kind: 'idle', text: '' })
    try {
      const r = await window.zylch.mailboxes.add({
        ...formParams(),
        preset: form.preset !== CUSTOM_PRESET ? form.preset : undefined
      })
      if (epoch !== contextEpoch.current) return
      if (!r.ok) {
        setSaveMsg({ kind: 'err', text: mailboxStatusText(r.status, r.message) })
        setTested(false)
        return
      }
      setForm(EMPTY_MAILBOX_FORM)
      setTest({ kind: 'idle', text: '' })
      setTested(false)
      setAddOpen(false)
      setSaveMsg({ kind: 'ok', text: `Added ${r.mailbox?.address ?? 'mailbox'}.` })
      await refresh()
      if (epoch === contextEpoch.current) announceChange()
    } catch (e) {
      if (epoch !== contextEpoch.current) return
      setSaveMsg({ kind: 'err', text: errorMessage(e) })
    } finally {
      if (epoch === contextEpoch.current) setSaving(false)
    }
  }

  const startEdit = (m: Mailbox): void => {
    setEditingId(m.id)
    setConfirmRemoveId(null)
    setRowMsg(null)
    setEditMsg({ kind: 'idle', text: '' })
    setEdit({
      password: '',
      imap_host: m.imap_host ?? '',
      imap_port: m.imap_port != null ? String(m.imap_port) : '',
      smtp_host: m.smtp_host ?? '',
      smtp_port: m.smtp_port != null ? String(m.smtp_port) : ''
    })
  }

  const handleUpdate = async (m: Mailbox): Promise<void> => {
    const epoch = contextEpoch.current
    setEditBusy(true)
    setEditMsg({ kind: 'idle', text: '' })
    try {
      const params: Parameters<typeof window.zylch.mailboxes.update>[0] = { mailbox_id: m.id }
      const imapHost = edit.imap_host.trim()
      const smtpHost = edit.smtp_host.trim()
      if (imapHost !== (m.imap_host ?? '')) params.imap_host = imapHost
      if (smtpHost !== (m.smtp_host ?? '')) params.smtp_host = smtpHost
      const imapPort = portValue(edit.imap_port)
      const smtpPort = portValue(edit.smtp_port)
      if (imapPort !== undefined && imapPort !== m.imap_port) params.imap_port = imapPort
      if (smtpPort !== undefined && smtpPort !== m.smtp_port) params.smtp_port = smtpPort
      if (edit.password) params.password = edit.password
      if (Object.keys(params).length === 1) {
        setEditMsg({ kind: 'err', text: 'Nothing changed.' })
        return
      }
      const r = await window.zylch.mailboxes.update(params)
      if (epoch !== contextEpoch.current) return
      if (!r.ok) {
        setEditMsg({ kind: 'err', text: mailboxStatusText(r.status, r.message) })
        return
      }
      setEditingId(null)
      setEdit((prev) => ({ ...prev, password: '' }))
      setRowMsg({ id: m.id, kind: 'ok', text: 'Saved and tested.' })
      await refresh()
      if (epoch === contextEpoch.current) announceChange()
    } catch (e) {
      if (epoch !== contextEpoch.current) return
      setEditMsg({ kind: 'err', text: errorMessage(e) })
    } finally {
      if (epoch === contextEpoch.current) setEditBusy(false)
    }
  }

  const handleRemove = async (m: Mailbox): Promise<void> => {
    const epoch = contextEpoch.current
    setRemoveBusy(true)
    setRowMsg(null)
    try {
      const r = await window.zylch.mailboxes.remove(m.id)
      if (epoch !== contextEpoch.current) return
      if (!r.ok) {
        setRowMsg({ id: m.id, kind: 'err', text: mailboxStatusText(r.status, r.message) })
        return
      }
      setConfirmRemoveId(null)
      await refresh()
      if (epoch === contextEpoch.current) announceChange()
    } catch (e) {
      if (epoch !== contextEpoch.current) return
      setRowMsg({ id: m.id, kind: 'err', text: errorMessage(e) })
    } finally {
      if (epoch === contextEpoch.current) setRemoveBusy(false)
    }
  }

  const hostFields = (
    values: Pick<MailboxForm, 'imap_host' | 'imap_port' | 'smtp_host' | 'smtp_port'>,
    onChange: (key: 'imap_host' | 'imap_port' | 'smtp_host' | 'smtp_port', value: string) => void,
    idPrefix: string
  ): JSX.Element => (
    <div className="grid grid-cols-[1fr_88px] gap-2">
      <label className="text-xs text-brand-grey-80">
        IMAP host
        <input
          id={`${idPrefix}-imap-host`}
          type="text"
          value={values.imap_host}
          onChange={(e) => onChange('imap_host', e.target.value)}
          spellCheck={false}
          className="mt-0.5 w-full text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
        />
      </label>
      <label className="text-xs text-brand-grey-80">
        Port
        <input
          id={`${idPrefix}-imap-port`}
          type="number"
          min={1}
          max={65535}
          value={values.imap_port}
          onChange={(e) => onChange('imap_port', e.target.value)}
          className="mt-0.5 w-full text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
        />
      </label>
      <label className="text-xs text-brand-grey-80">
        SMTP host
        <input
          id={`${idPrefix}-smtp-host`}
          type="text"
          value={values.smtp_host}
          onChange={(e) => onChange('smtp_host', e.target.value)}
          spellCheck={false}
          className="mt-0.5 w-full text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
        />
      </label>
      <label className="text-xs text-brand-grey-80">
        Port
        <input
          id={`${idPrefix}-smtp-port`}
          type="number"
          min={1}
          max={65535}
          value={values.smtp_port}
          onChange={(e) => onChange('smtp_port', e.target.value)}
          className="mt-0.5 w-full text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
        />
      </label>
    </div>
  )

  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg shadow-sm p-4 space-y-4">
      <div>
        <div className="text-sm font-semibold text-brand-black">Mailboxes</div>
        <p className="text-xs text-brand-grey-80 mt-1">
          Every mailbox listed here is synced, and its messages feed memory and tasks like the
          primary&apos;s. Outgoing mail always leaves from the primary mailbox, the address above.
        </p>
      </div>

      {loadError && <p className="text-xs text-brand-danger">Mailboxes unavailable: {loadError}</p>}
      {mailboxes === null && !loadError && (
        <p className="text-xs text-brand-grey-80">Loading mailboxes…</p>
      )}

      {mailboxes && mailboxes.length > 0 && (
        <ul className="divide-y divide-brand-mid-grey border border-brand-mid-grey rounded">
          {mailboxes.map((m) => {
            const isEditing = editingId === m.id
            const isConfirming = confirmRemoveId === m.id
            return (
              <li key={m.id} className="px-3 py-2 text-xs" data-mailbox-id={m.id}>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-brand-black break-all">{m.address}</span>
                  {m.is_primary && (
                    <span className="px-1.5 py-0.5 rounded bg-brand-blue/10 text-brand-grey-80 border border-brand-blue/30">
                      Primary
                    </span>
                  )}
                  <span
                    className={
                      'px-1.5 py-0.5 rounded border ' +
                      (m.state === 'ok'
                        ? 'bg-brand-light-grey text-brand-grey-80 border-brand-mid-grey'
                        : m.state === 'error'
                          ? 'bg-brand-danger/10 text-brand-danger border-brand-danger/30'
                          : 'bg-brand-orange/10 text-brand-orange border-brand-orange/40')
                    }
                  >
                    {m.state === 'ok' ? 'ok' : m.state === 'error' ? 'error' : 'never synced'}
                  </span>
                  {!m.configured && (
                    <span className="text-brand-danger">no password stored</span>
                  )}
                  {!m.is_primary && (
                    <span className="ml-auto flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => (isEditing ? setEditingId(null) : startEdit(m))}
                        disabled={editBusy || removeBusy}
                        className="px-2 py-0.5 border rounded text-brand-grey-80 hover:text-brand-black disabled:opacity-50"
                      >
                        {isEditing ? 'Close' : 'Edit'}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setConfirmRemoveId(isConfirming ? null : m.id)
                          setEditingId(null)
                          setRowMsg(null)
                        }}
                        disabled={editBusy || removeBusy}
                        className="px-2 py-0.5 border rounded text-brand-danger border-brand-danger/30 hover:bg-brand-danger/10 disabled:opacity-50"
                      >
                        Remove
                      </button>
                    </span>
                  )}
                </div>
                <div className="text-brand-grey-80 mt-0.5">
                  Last sync: {formatSyncTime(m.last_sync_at)}
                  {m.imap_host && (
                    <span>
                      {' '}
                      · {m.imap_host}
                      {m.imap_port ? `:${m.imap_port}` : ''}
                    </span>
                  )}
                </div>
                {m.last_error && (
                  <div className="text-brand-danger mt-0.5 break-words">{m.last_error}</div>
                )}
                {rowMsg && rowMsg.id === m.id && (
                  <div
                    className={
                      'mt-1 ' + (rowMsg.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80')
                    }
                  >
                    {rowMsg.text}
                  </div>
                )}
                {isConfirming && (
                  <div
                    role="dialog"
                    aria-label={`Remove ${m.address}`}
                    className="mt-2 p-2 rounded border border-brand-danger/30 bg-brand-danger/10 text-brand-black"
                  >
                    <div>
                      Remove {m.address}? Its messages leave the inbox, search and tasks; what
                      memory already learned from them is kept. Adding the address again brings
                      them back.
                    </div>
                    <div className="mt-2 flex gap-2">
                      <button
                        type="button"
                        onClick={() => void handleRemove(m)}
                        disabled={removeBusy}
                        className="px-2 py-0.5 rounded bg-brand-danger text-white disabled:opacity-50"
                      >
                        {removeBusy ? 'Removing…' : 'Remove mailbox'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmRemoveId(null)}
                        disabled={removeBusy}
                        className="px-2 py-0.5 border rounded text-brand-grey-80"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
                {isEditing && (
                  <div className="mt-2 space-y-2">
                    {hostFields(edit, (key, value) => setEdit((prev) => ({ ...prev, [key]: value })), `edit-${m.id}`)}
                    <label className="block text-xs text-brand-grey-80">
                      New password (leave empty to keep the stored one)
                      <input
                        id={`edit-${m.id}-password`}
                        type="password"
                        autoComplete="new-password"
                        value={edit.password}
                        onChange={(e) => setEdit((prev) => ({ ...prev, password: e.target.value }))}
                        className="mt-0.5 w-full text-xs border border-brand-mid-grey rounded px-2 py-1"
                      />
                    </label>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleUpdate(m)}
                        disabled={editBusy}
                        className="px-3 py-1 text-xs bg-brand-black text-white rounded disabled:bg-brand-mid-grey"
                      >
                        {editBusy ? 'Testing and saving…' : 'Save changes'}
                      </button>
                      <span className="text-brand-grey-80">
                        The connection is tested before the change is stored.
                      </span>
                    </div>
                    {editMsg.text && (
                      <p className={editMsg.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80'}>
                        {editMsg.text}
                      </p>
                    )}
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}

      <div className="border-t pt-3">
        {!addOpen ? (
          <div className="flex items-center gap-3">
            <button
              type="button"
              disabled={!!loadError || mailboxes === null}
              onClick={() => {
                setAddOpen(true)
                setSaveMsg({ kind: 'idle', text: '' })
              }}
              className="px-3 py-1 text-xs bg-brand-black text-white rounded"
            >
              Add mailbox
            </button>
            {saveMsg.text && (
              <span className={`text-xs ${saveMsg.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80'}`}>
                {saveMsg.text}
              </span>
            )}
          </div>
        ) : (
          <div className="space-y-2">
            <div className="text-xs font-semibold text-brand-black">Add mailbox</div>
            <label className="block text-xs text-brand-grey-80">
              Provider
              <select
                id="mailbox-add-preset"
                value={form.preset}
                onChange={(e) => applyPreset(e.target.value)}
                className="mt-0.5 w-full text-xs border border-brand-mid-grey rounded px-2 py-1 bg-white"
              >
                <option value={CUSTOM_PRESET}>Custom (enter the servers below)</option>
                {presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs text-brand-grey-80">
              Email address
              <input
                id="mailbox-add-address"
                type="email"
                value={form.address}
                onChange={(e) => onAddressChange(e.target.value)}
                spellCheck={false}
                autoComplete="off"
                className="mt-0.5 w-full text-xs font-mono border border-brand-mid-grey rounded px-2 py-1"
              />
            </label>
            <label className="block text-xs text-brand-grey-80">
              {passwordLabel}
              <input
                id="mailbox-add-password"
                type="password"
                autoComplete="new-password"
                value={form.password}
                onChange={(e) => setFormField('password', e.target.value)}
                className="mt-0.5 w-full text-xs border border-brand-mid-grey rounded px-2 py-1"
              />
            </label>
            {hostFields(form, (key, value) => setFormField(key, value), 'mailbox-add')}
            <div className="flex items-center gap-2 flex-wrap">
              <button
                type="button"
                onClick={() => void handleTest()}
                disabled={!canTest}
                className="px-2 py-1 text-xs border rounded text-brand-grey-80 hover:text-brand-black disabled:opacity-50"
              >
                {test.kind === 'busy' ? 'Testing…' : 'Test connection'}
              </button>
              <button
                type="button"
                onClick={() => void handleAdd()}
                disabled={!tested || saving}
                title={tested ? undefined : 'Test the connection first'}
                className="px-3 py-1 text-xs bg-brand-black text-white rounded disabled:bg-brand-mid-grey"
              >
                {saving ? 'Saving…' : 'Save'}
              </button>
              <button
                type="button"
                onClick={() => {
                  testRequest.current++
                  setAddOpen(false)
                  setForm(EMPTY_MAILBOX_FORM)
                  setTest({ kind: 'idle', text: '' })
                  setTested(false)
                  setSaveMsg({ kind: 'idle', text: '' })
                }}
                disabled={saving}
                className="px-2 py-1 text-xs border rounded text-brand-grey-80"
              >
                Cancel
              </button>
            </div>
            {test.text && (
              <p className={`text-xs ${test.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80'}`}>
                {test.text}
              </p>
            )}
            {saveMsg.text && (
              <p className={`text-xs ${saveMsg.kind === 'err' ? 'text-brand-danger' : 'text-brand-grey-80'}`}>
                {saveMsg.text}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function AccountCard(): JSX.Element {
  // Read Firebase user synchronously — by the time Settings renders,
  // FirebaseAuthGate has already accepted the session.
  const user = auth.currentUser
  const email = user?.email || '—'
  const uid = user?.uid || ''
  return (
    <div className="bg-white border border-brand-mid-grey rounded-lg shadow-sm p-4 flex items-start justify-between gap-3">
      <div>
        <div className="text-sm font-semibold text-brand-black">{email}</div>
        {uid && (
          <div className="text-xs text-brand-grey-80 mt-0.5 font-mono">
            uid <span className="opacity-60">{uid}</span>
          </div>
        )}
        <p className="text-xs text-brand-grey-80 mt-1">
          Same MrCall account used in the dashboard. Sign out to switch users.
        </p>
      </div>
      <button
        onClick={() => performSignOut()}
        className="px-3 py-1.5 text-xs border rounded text-brand-grey-80 hover:bg-brand-light-grey shrink-0"
      >
        Sign out
      </button>
    </div>
  )
}

interface FieldRowProps {
  field: FieldDescriptor
  value: string
  onChange: (v: string) => void
  isDirty: boolean
}

/** Friendly model-tier dropdown for `type: 'model'` fields.
 *
 * A custom popover (not a native <select>) because we need two things the
 * OS menu can't render portably: the per-knob *suggested* tier greyed with a
 * "Suggested" tag, and a ✓ tick on the currently-chosen row. Values written
 * to the .env are the canonical model ids from the engine schema; the empty
 * string means "Engine default" (left unset — current engine behaviour). */
export function ModelSelect({
  id,
  value,
  choices,
  suggested,
  isDirty,
  onChange
}: {
  id: string
  value: string
  choices: ModelChoice[]
  suggested?: string
  isDirty: boolean
  onChange: (v: string) => void
}): JSX.Element {
  const [open, setOpen] = useState(false)
  const wrap = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent): void => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // "Engine default" is the implicit first row (empty value). A non-empty
  // value not in `choices` (a legacy / hand-set id) still shows verbatim so
  // we never hide what's actually in the .env.
  const rows: ModelChoice[] = [{ value: '', label: 'Engine default', note: 'Leave unset' }, ...choices]
  const current =
    rows.find((r) => r.value === value) ??
    (value ? { value, label: value, note: 'Custom id' } : rows[0])

  const btn =
    'w-full px-3 py-2 border rounded text-sm flex items-center justify-between gap-2 ' +
    'focus:outline-none focus:ring-2 focus:ring-brand-mid-grey ' +
    (isDirty ? 'border-brand-orange bg-brand-orange/10' : 'border-brand-mid-grey')

  return (
    <div className="relative" ref={wrap}>
      <button
        id={id}
        type="button"
        className={btn}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="truncate text-left">
          {current.label}
          {current.value !== '' && (
            <span className="ml-2 text-brand-mid-grey font-mono text-[10px]">{current.value}</span>
          )}
        </span>
        <span className="text-brand-grey-80 text-xs shrink-0">▾</span>
      </button>
      {open && (
        <ul
          role="listbox"
          className="absolute z-20 mt-1 w-full max-h-72 overflow-auto rounded border border-brand-mid-grey bg-white shadow-lg py-1"
        >
          {rows.map((r) => {
            const isSuggested = !!suggested && r.value === suggested
            const isSelected = r.value === value
            return (
              <li key={r.value || '__default__'}>
                <button
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  onClick={() => {
                    onChange(r.value)
                    setOpen(false)
                  }}
                  className={
                    'w-full text-left px-3 py-2 text-sm flex items-center gap-2 hover:bg-brand-light-grey ' +
                    (isSuggested ? 'bg-brand-light-grey' : '')
                  }
                >
                  <span className="w-4 shrink-0 text-brand-orange">
                    {isSelected && <Icon name="check" size={14} />}
                  </span>
                  <span className="flex-1">
                    <span className="font-medium">{r.label}</span>
                    {r.note && <span className="ml-2 text-xs text-brand-grey-80">{r.note}</span>}
                  </span>
                  {isSuggested && (
                    <span className="shrink-0 text-[10px] uppercase tracking-wide text-brand-grey-80 border border-brand-mid-grey rounded px-1.5 py-0.5">
                      Suggested
                    </span>
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

// ─── Business picker (SMS_BUSINESS_ID) ───────────────────────────────
//
// SMS_BUSINESS_ID must be a real StarChat businessId (an opaque string). Typing it
// blind is a footgun: a wrong value gets a cryptic 400/403 only later,
// when something bills it. This picker resolves it from the businesses
// the signed-in account can actually see, via the engine RPCs that hit
// StarChat directly (`mrcall.list_my_businesses` / `mrcall.search_businesses`).
//
// Search is a server-side SQL LIKE: the term must be wrapped in `%...%`
// (mirrors mrcall-dashboard's /businesses search) — a bare term is an
// exact match. That makes it scale to a reseller/admin with ~1000
// businesses: we never page them all client-side, we `%q%` search.
function bizLabel(b: Business): string {
  const person = [b.name, b.surname].filter(Boolean).join(' ').trim()
  return b.companyName || b.nickname || person || b.businessId
}

// Kept for callers of the original routing helper; discovery uses all filters.
export function businessQuery(query: string): Record<string, string> | null {
  return businessQueries(query)[0] ?? null
}
const asBusinesses = checkedBusinesses

// Validate a businessId against the caller's visible set (role-scoped by
// StarChat). Returns true when it resolves, false when it doesn't, and
// null when we couldn't check (e.g. not signed in) — callers must not
// treat null as invalid.
export async function validateBusinessId(bid: string): Promise<boolean | null> {
  try {
    const r = await window.zylch.mrcall.searchBusinesses({ businessId: bid, limit: 1 })
    return asBusinesses(r.businesses).some((b) => b.businessId === bid)
  } catch {
    return null
  }
}

export function BusinessPicker({
  id,
  value,
  isDirty,
  onChange,
  lookupTimeoutMs = 12000
}: {
  id: string
  value: string
  isDirty: boolean
  onChange: (v: string) => void
  lookupTimeoutMs?: number
}): JSX.Element {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<Business[]>([])
  const [loading, setLoading] = useState(false)
  const [currentLabel, setCurrentLabel] = useState<string | null>(null)
  const [invalid, setInvalid] = useState(false)
  const [error, setError] = useState<string | null>(() => isAuthSessionActive() ? null : 'Sign in to MrCall again to search for a business.')
  const [partial, setPartial] = useState(false)
  const [truncated, setTruncated] = useState(false)
  const [retry, setRetry] = useState(0)
  const [context, setContext] = useState(0)
  const [ready, setReady] = useState(isAuthSessionActive)
  const wrap = useRef<HTMLDivElement>(null)
  const pending = useRef<AbortController | null>(null)
  const lookup = useMemo(() => createBusinessLookup(window.zylch.mrcall), [])

  useEffect(() => {
    let previousUser = auth.currentUser
    let authAvailable = isAuthSessionActive()
    let transportAvailable = true
    const invalidate = (available: boolean, message: string): void => {
      pending.current?.abort()
      setResults([])
      setCurrentLabel(null)
      setInvalid(false)
      setLoading(false)
      setPartial(false)
      setTruncated(false)
      setError(message)
      setReady(available)
      setContext(n => n + 1)
    }
    const offAuth = onAuthStateChanged(auth, user => {
      if (user === previousUser) return
      previousUser = user
      authAvailable = isAuthSessionActive()
      invalidate(authAvailable && transportAvailable, 'The signed-in account changed. Search again.')
    })
    const offSession = onAuthSessionInvalidated(() => {
      authAvailable = false
      invalidate(false, 'Sign in to MrCall again to search for a business.')
    })
    const offStatus = window.zylch.onSidecarStatus(status => {
      transportAvailable = status.alive
      invalidate(authAvailable && transportAvailable, authAvailable
        ? 'The backend connection changed. Search again.'
        : 'Sign in to MrCall again to search for a business.')
    })
    return () => { pending.current?.abort(); offAuth(); offSession(); offStatus() }
  }, [])

  // Resolve an existing selection, but never adopt a business without a click.
  useEffect(() => {
    if (open || !ready) return
    setCurrentLabel(null)
    setInvalid(false)
    if (!value) return
    let cancelled = false
    const controller = new AbortController()
    pending.current = controller
    void boundedBusinessLookup(lookup, { businessId: value }, controller, lookupTimeoutMs).then(result => {
      if (cancelled || controller.signal.aborted) return
      const business = result.businesses.find(item => item.businessId === value)
      setCurrentLabel(business ? bizLabel(business) : null)
      setInvalid(!business && !result.partial)
      setError(result.partial ? 'Business search is incomplete. Retry the search.' : null)
    }).catch(reason => {
      if (!cancelled && businessSearchError(reason).code !== 'cancelled') setError(businessSearchMessage(reason))
    })
    return () => { cancelled = true; controller.abort() }
  }, [value, open, ready, context, lookup, lookupTimeoutMs])

  useEffect(() => {
    if (!open || !ready) return
    let cancelled = false
    const controller = new AbortController()
    pending.current = controller
    setLoading(true)
    setResults([])
    setError(null)
    setPartial(false)
    setTruncated(false)
    const timer = setTimeout(() => {
      void boundedBusinessLookup(lookup, query, controller, lookupTimeoutMs).then(result => {
        if (cancelled || controller.signal.aborted) return
        setResults(result.businesses)
        setPartial(result.partial)
        setTruncated(result.truncated)
        setError(result.partial ? 'Business search is incomplete. Some searches failed; retry.' : null)
      }).catch(reason => {
        if (!cancelled && businessSearchError(reason).code !== 'cancelled') setError(businessSearchMessage(reason))
      }).finally(() => { if (!cancelled) setLoading(false) })
    }, query.trim() ? 250 : 0)
    return () => { cancelled = true; clearTimeout(timer); controller.abort() }
  }, [open, query, retry, ready, context, lookup, lookupTimeoutMs])

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent): void => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const pick = (b: Business): void => {
    onChange(b.businessId)
    setError(null)
    setCurrentLabel(bizLabel(b))
    setInvalid(false)
    setOpen(false)
    setQuery('')
  }

  const btn =
    'w-full px-3 py-2 border rounded text-sm flex items-center justify-between gap-2 ' +
    'focus:outline-none focus:ring-2 focus:ring-brand-mid-grey ' +
    (invalid
      ? 'border-brand-danger bg-brand-danger/10'
      : isDirty
        ? 'border-brand-orange bg-brand-orange/10'
        : 'border-brand-mid-grey')

  return (
    <div className="relative" ref={wrap}>
      <button
        id={id}
        type="button"
        className={btn}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="truncate text-left">
          {value ? (
            <>
              {invalid && <span className="text-brand-danger mr-1">⚠</span>}
              <span className={invalid ? 'text-brand-danger' : ''}>{currentLabel ?? value}</span>
              <span className="ml-2 text-brand-mid-grey font-mono text-[10px]">{value}</span>
            </>
          ) : (
            <span className="text-brand-grey-80">Select a business…</span>
          )}
        </span>
        <span className="text-brand-grey-80 text-xs shrink-0">▾</span>
      </button>
      {invalid && (
        <div className="text-xs text-brand-danger mt-1">
          This business ID isn’t one your account can bill — pick the right one below.
        </div>
      )}
      {!open && error && <p role="alert" className="text-xs text-brand-danger mt-1">{error}</p>}
      {open && (
        <div className="absolute z-20 mt-1 w-full rounded border border-brand-mid-grey bg-white shadow-lg">
          <div className="p-2 border-b border-brand-light-grey">
            <input
              autoFocus
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by name, email, or paste a business ID…"
              className="w-full px-2 py-1.5 border border-brand-mid-grey rounded text-sm focus:outline-none focus:ring-2 focus:ring-brand-mid-grey"
            />
          </div>
          {error && <div role="alert" className="px-3 py-2 text-sm text-brand-danger">
            {error}
            <button type="button" className="ml-2 underline" disabled={!ready || loading} onClick={() => setRetry(n => n + 1)}>Retry search</button>
          </div>}
          <ul role="listbox" className="max-h-64 overflow-auto py-1">
            {loading ? (
              <li className="px-3 py-2 text-sm text-brand-grey-80">Searching…</li>
            ) : !error && results.length === 0 ? (
              <li className="px-3 py-2 text-sm text-brand-grey-80">
                {query.trim() ? 'No matching business.' : 'No businesses found.'}
              </li>
            ) : (
              results.map((b) => (
                <li key={b.businessId}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={b.businessId === value}
                    onClick={() => pick(b)}
                    className="w-full text-left px-3 py-2 text-sm flex items-center gap-2 hover:bg-brand-light-grey"
                  >
                    <span className="w-4 shrink-0 text-brand-orange">
                      {b.businessId === value && <Icon name="check" size={14} />}
                    </span>
                    <span className="flex-1 min-w-0">
                      <span className="font-medium block truncate">{bizLabel(b)}</span>
                      <span className="text-xs text-brand-grey-80 block truncate">
                        {b.emailAddress || b.businessPhoneNumber || ''}
                        <span className="ml-2 font-mono text-[10px]">{b.businessId}</span>
                      </span>
                    </span>
                  </button>
                </li>
              ))
            )}
          </ul>
          {(truncated || partial) && (
            <div className="px-3 py-1.5 text-xs text-brand-grey-80 border-t border-brand-light-grey">
              {truncated ? 'More businesses may match — refine your search.' : 'Results are incomplete.'}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function FieldRow({ field, value, onChange, isDirty }: FieldRowProps): JSX.Element {
  const id = `field-${field.key}`
  const baseInput =
    'w-full px-3 py-2 border rounded text-sm focus:outline-none focus:ring-2 focus:ring-brand-mid-grey ' +
    (isDirty ? 'border-brand-orange bg-brand-orange/10' : 'border-brand-mid-grey')

  let control: JSX.Element
  if (field.key === 'SMS_BUSINESS_ID') {
    control = <BusinessPicker id={id} value={value} isDirty={isDirty} onChange={onChange} />
  } else if (field.type === 'model' && field.model_choices) {
    control = (
      <ModelSelect
        id={id}
        value={value}
        choices={field.model_choices}
        suggested={field.suggested}
        isDirty={isDirty}
        onChange={onChange}
      />
    )
  } else if (field.type === 'select' && field.options) {
    // When the stored value is empty, show the schema default as the
    // selected option (purely visual — we don't write it back unless the
    // user actively changes the select, so an untouched default stays
    // unset in the .env and the engine applies its own default).
    control = (
      <select
        id={id}
        value={value || field.default || ''}
        onChange={(e) => onChange(e.target.value)}
        className={baseInput}
      >
        {field.options.map((opt) => (
          <option key={opt} value={opt}>
            {field.key === 'LLM_PROVIDER' ? ({ mrcall: 'MrCall credits — no personal key', anthropic: 'Personal Anthropic key', openrouter: 'Personal OpenRouter key' }[opt] || opt) : opt}
          </option>
        ))}
      </select>
    )
  } else if (field.type === 'textarea') {
    control = (
      <textarea
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        rows={3}
        className={baseInput}
      />
    )
  } else if (field.type === 'password') {
    control = (
      <input
        id={id}
        type="password"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete="new-password"
        className={baseInput}
      />
    )
  } else if (field.type === 'number') {
    control = (
      <input
        id={id}
        type="number"
        value={value}
        placeholder={field.default}
        onChange={(e) => onChange(e.target.value)}
        className={baseInput}
      />
    )
  } else {
    control = (
      <input
        id={id}
        type="text"
        value={value}
        placeholder={field.default}
        onChange={(e) => onChange(e.target.value)}
        className={baseInput}
      />
    )
  }

  const pickDirectories = async (): Promise<void> => {
    try {
      const picked = await window.zylch.files.selectDirectories()
      if (picked.length === 0) return
      if (field.picker === 'directory') {
        // Single-directory field — last pick wins.
        onChange(picked[picked.length - 1])
      } else {
        // Multi-directory field — append, dedup, join with ", ".
        const existing = value
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean)
        const merged = Array.from(new Set([...existing, ...picked])).join(', ')
        onChange(merged)
      }
    } catch {
      /* user cancelled or dialog failed — silent */
    }
  }

  return (
    <div>
      <label htmlFor={id} className="block text-xs font-medium text-brand-grey-80 mb-1">
        {field.label}
        {!field.optional && <span className="text-brand-danger ml-1">*</span>}
        <span className="ml-2 text-brand-mid-grey font-mono text-[10px]">{field.key}</span>
      </label>
      {field.picker ? (
        <div className="flex gap-2">
          <div className="flex-1">{control}</div>
          <button
            type="button"
            onClick={pickDirectories}
            className="px-3 py-2 text-sm border border-brand-mid-grey rounded hover:bg-brand-light-grey transition-colors inline-flex items-center gap-1.5"
            title="Pick folder(s) in Finder"
          >
            <Icon name="folder" size={14} />
            Browse…
          </button>
        </div>
      ) : (
        control
      )}
      {field.help && <div className="text-xs text-brand-grey-80 mt-1">{field.help}</div>}
    </div>
  )
}

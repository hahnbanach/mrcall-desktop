import { useEffect, useState } from 'react'
import { auth } from '../firebase/config'
import { SETTINGS_ROLES, roleLabel } from '../lib/modelRoles'

const BASE_KEYS: Record<string, string> = {
  anthropic: 'ANTHROPIC_MODEL', openrouter: 'OPENROUTER_MODEL', mrcall: 'MRCALL_CREDITS_MODEL'
}
// The job-model fields, named as Saved models names their lines (lib/modelRoles).
const ROLES: Record<string, string> = Object.fromEntries(SETTINGS_ROLES.map(key => [key, roleLabel(key)]))
export const MODEL_FIELDS = new Set([...Object.values(BASE_KEYS), ...Object.keys(ROLES)])
type Model = { id: string; label: string; provider: string }

type Snapshot = Record<string, string>
type Catalog = { provider: string; snapshot: Snapshot; uid: string; models: Model[]; reason: string }

export default function ModelPolicy({ provider, values, snapshot, onChange }: {
  provider: string; values: Record<string, string>; snapshot: Snapshot | null
  onChange: (key: string, value: string) => void
}): JSX.Element {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const uid = auth.currentUser?.uid
  useEffect(() => {
    if (!snapshot || !uid) return
    let active = true
    const accept = (models: Model[], reason: string) => {
      if (active && uid === auth.currentUser?.uid) setCatalog({ provider, snapshot, uid, models, reason })
    }
    window.zylch.llm.models(provider).then(result => {
      accept(result.models, result.available ? '' : result.reason)
    }).catch(() => accept([], 'Model catalog unavailable. Check the connection or update the engine.'))
    return () => { active = false }
  }, [provider, snapshot, uid])
  const current = catalog && catalog.provider === provider && catalog.snapshot === snapshot && catalog.uid === uid
    ? catalog : null
  const models = current?.models ?? []
  const reason = !snapshot || !uid ? 'Waiting for verified engine settings.' : current?.reason ?? 'Loading available models…'
  const base = BASE_KEYS[provider]
  const preset = values.LLM_MODEL_PRESET || 'custom'
  const overrides = Object.keys(ROLES).filter(key => values[key])
  const control = (key: string, label: string) => {
    const value = values[key] || ''
    return <label key={key} className="block text-sm">{label}
      <select aria-label={label} className="block w-full border rounded p-2" value={value}
        disabled={!models.length} onChange={event => {
          if (key === base) onChange('LLM_MODEL_PRESET', 'custom')
          onChange(key, event.target.value)
        }}>
        <option value="">{key === base ? 'Keep engine default' : 'Inherit default model'}</option>
        {value && !models.some(model => model.id === value) && <option value={value}>{value} — saved; unavailable with this billing choice</option>}
        {models.map(model => <option key={model.id} value={model.id}>{model.label} · {model.provider}</option>)}
      </select>
    </label>
  }
  return <div className="border rounded p-3 space-y-3" aria-label="Model selection">
    <p className="font-medium text-sm">Which model works on your data?</p>
    <p className="text-xs text-brand-grey-80">{provider === 'mrcall'
      ? 'Paid with MrCall credits. Models below come from your billing server; no personal API key is needed.'
      : 'Paid directly using the personal API key saved on your engine.'}</p>
    {reason && <p role="status" className="text-sm">{reason}</p>}
    {preset !== 'custom' && <p role="status" className="text-sm font-medium">
      {preset} preset is a price ceiling: the engine resolves each job's model within it (Saved models shows the result after Save). The saved custom model below is inactive.
    </p>}
    {control(base, preset === 'custom' ? 'Default model' : 'Saved custom model — inactive while preset is selected')}
    {overrides.length > 0 && <p className="text-sm">{overrides.length} saved job override(s) remain active and take priority over the default. Review Advanced job models.</p>}
    <details className="space-y-3">
      <summary className="text-sm cursor-pointer">Advanced job models</summary>
      {Object.entries(ROLES).map(([key, label]) => control(key, label))}
    </details>
    <p className="text-xs text-brand-grey-80">Policy: {preset}. Choosing a default switches to custom; existing job overrides stay active. Nothing changes until Save. Model quality on your work must be evaluated separately from price.</p>
  </div>
}

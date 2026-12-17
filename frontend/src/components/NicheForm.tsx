import { useState, type FormEvent, type KeyboardEvent } from 'react'
import { useCreateNiche } from '../api/hooks'

const SUBREDDIT = /^[A-Za-z0-9_]{3,21}$/
const MAX = 5

function clean(raw: string) {
  return raw.trim().replace(/^\/?r\//i, '')
}

export function NicheForm({ onDone }: { onDone: () => void }) {
  const create = useCreateNiche()
  const [name, setName] = useState('')
  const [subs, setSubs] = useState<string[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)

  const add = (raw: string) => {
    const value = clean(raw)
    if (!value) return true
    if (!SUBREDDIT.test(value)) {
      setError(`“${value}” isn't a valid subreddit name (3–21 letters, numbers or underscores).`)
      return false
    }
    if (subs.length >= MAX) {
      setError(`A niche can have at most ${MAX} subreddits.`)
      return false
    }
    if (!subs.some((s) => s.toLowerCase() === value.toLowerCase())) setSubs([...subs, value])
    setDraft('')
    setError(null)
    return true
  }

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' || e.key === ',') {
      e.preventDefault()
      add(draft)
    } else if (e.key === 'Backspace' && !draft && subs.length) {
      setSubs(subs.slice(0, -1))
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (draft && !add(draft)) return
    const finalSubs = draft ? [...new Set([...subs, clean(draft)])] : subs
    if (!name.trim()) return setError('Give the niche a name.')
    if (finalSubs.length === 0) return setError('Add at least one subreddit.')
    create.mutate({ name: name.trim(), subreddits: finalSubs }, { onSuccess: onDone, onError: (err) => setError(err.message) })
  }

  return (
    <form className="card" onSubmit={submit} style={{ marginBottom: 24 }}>
      <div className="card-header">
        <h2 className="card-title">New niche</h2>
      </div>
      <div className="card-body stack" style={{ gap: 18 }}>
        <div className="field">
          <label className="label" htmlFor="niche-name">Name</label>
          <input id="niche-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Indie SaaS founders" maxLength={80} autoFocus />
        </div>
        <div className="field">
          <label className="label" htmlFor="niche-subs">Subreddits</label>
          <div className="tag-input">
            {subs.map((s) => (
              <span className="tag" key={s}>
                r/{s}
                <button type="button" aria-label={`Remove r/${s}`} onClick={() => setSubs(subs.filter((x) => x !== s))}>×</button>
              </span>
            ))}
            <input id="niche-subs" value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} onBlur={() => draft && add(draft)} placeholder={subs.length ? '' : 'Type a name and press Enter'} />
          </div>
          <span className="hint">Up to {MAX}. Press Enter or comma after each one.</span>
        </div>
        {error && <p className="error-text" role="alert">{error}</p>}
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn" onClick={onDone}>Cancel</button>
          <button className="btn btn-primary" disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create niche'}</button>
        </div>
      </div>
    </form>
  )
}

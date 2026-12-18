import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useDeleteNiche, useMe, useNiches } from '../api/hooks'
import { NicheForm } from '../components/NicheForm'
import { formatDate } from '../lib/format'

export function Niches() {
  const niches = useNiches()
  const remove = useDeleteNiche()
  const demo = useMe().data?.demo ?? false
  const [creating, setCreating] = useState(false)

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Niches</h1>
          <p className="page-sub">A niche is a topic plus the subreddits where it's discussed.</p>
        </div>
        {!creating && !demo && <button className="btn btn-primary" onClick={() => setCreating(true)}>New niche</button>}
      </div>

      {creating && <NicheForm onDone={() => setCreating(false)} />}

      {niches.isPending ? (
        <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
      ) : niches.data && niches.data.length > 0 ? (
        <section className="card">
          <table className="table">
            <thead>
              <tr><th>Name</th><th>Subreddits</th><th>Created</th><th aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {niches.data.map((n) => (
                <tr key={n.id}>
                  <td className="cell-strong"><Link to={`/niches/${n.id}`}>{n.name}</Link></td>
                  <td><div className="row">{n.subreddits.map((s) => <span key={s} className="chip sub-chip">r/{s}</span>)}</div></td>
                  <td style={{ color: 'var(--text-3)' }}>{formatDate(n.created_at)}</td>
                  <td style={{ textAlign: 'right' }}>
                    {!demo && <button
                      className="btn btn-ghost btn-sm btn-danger"
                      onClick={() => window.confirm(`Delete “${n.name}” and all of its posts and analyses?`) && remove.mutate(n.id)}
                    >
                      Delete
                    </button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : (
        !creating && !demo && (
          <div className="card">
            <div className="empty">
              <h3>No niches yet</h3>
              <p>Create your first niche to start collecting posts and finding pain points.</p>
              <button className="btn btn-primary" onClick={() => setCreating(true)}>Create a niche</button>
            </div>
          </div>
        )
      )}
    </>
  )
}

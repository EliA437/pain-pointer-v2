import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { isActive, useAnalysis, useCategories, useMe, useNiche, useNicheJobs, useNicheStats, useStartJob, useThemes, type JobKind } from '../api/hooks'
import { CategoryChart } from '../components/CategoryChart'
import { JobProgress } from '../components/JobProgress'
import { PainPointTable } from '../components/PainPointTable'
import { StatTile } from '../components/StatTile'
import { ThemeCards } from '../components/ThemeCards'
import { formatNumber, plural, timeAgo } from '../lib/format'

export function NicheDashboard() {
  const { id = '' } = useParams()
  const niche = useNiche(id)
  const jobs = useNicheJobs(id)
  const analysis = useAnalysis(id)
  const categories = useCategories(id)
  const themes = useThemes(id)
  const stats = useNicheStats(id)
  const start = useStartJob(id)
  const demo = useMe().data?.demo ?? false

  if (niche.isPending) return <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
  if (niche.error || !niche.data) {
    return (
      <div className="card">
        <div className="empty">
          <h3>Niche not found</h3>
          <p>It may have been deleted, or it belongs to another account.</p>
          <Link className="btn" to="/">Back to niches</Link>
        </div>
      </div>
    )
  }

  const jobList = jobs.data ?? []
  const busy = (kind: JobKind) => jobList.some((j) => j.kind === kind && isActive(j)) || (start.isPending && start.variables === kind)
  const run = (kind: JobKind) => start.mutate(kind)
  const a = analysis.data
  const topCategory = categories.data?.[0]
  const collected = stats.data?.post_count ?? 0

  return (
    <div className="stack">
      <div>
        <p className="crumbs"><Link to="/">Niches</Link> / {niche.data.name}</p>
        <div className="page-header" style={{ marginBottom: 0 }}>
          <div>
            <h1 className="page-title">{niche.data.name}</h1>
            <div className="row" style={{ marginTop: 8 }}>
              {niche.data.subreddits.map((s) => <span key={s} className="chip sub-chip">r/{s}</span>)}
            </div>
          </div>
          {!demo && (
            <div className="row">
              <button className="btn" disabled={busy('collect')} onClick={() => run('collect')}>Collect posts</button>
              <button className="btn" disabled={busy('themes')} onClick={() => run('themes')}>Update themes</button>
              <button className="btn btn-primary" disabled={busy('analyze')} onClick={() => run('analyze')}>{a ? 'Reanalyze' : 'Analyze'}</button>
            </div>
          )}
        </div>
      </div>

      {start.error && <div className="alert" role="alert">{start.error instanceof ApiError && start.error.status === 409 ? 'That job is already running.' : start.error.message}</div>}
      <JobProgress jobs={jobList} postCount={stats.data?.post_count} painPoints={a?.pain_points.length} />

      {analysis.isPending ? (
        <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
      ) : a ? (
        <>
          <div className="tiles">
            <StatTile label="Posts analyzed" value={formatNumber(a.post_count)} />
            <StatTile label="Pain points found" value={formatNumber(a.pain_points.length)} />
            <StatTile label="Top category" value={topCategory?.category ?? '—'} note={topCategory ? `${formatNumber(topCategory.mentions)} mentions` : undefined} />
            <StatTile label="Last analyzed" value={timeAgo(a.created_at)} note={a.model} />
          </div>
          <ThemeCards themes={themes.data} />
          <div className="grid-2">
            <PainPointTable nicheId={id} points={a.pain_points} />
            {categories.data && <CategoryChart data={categories.data} />}
          </div>
        </>
      ) : (
        <>
          <div className="card">
            <div className="empty">
              {collected > 0 ? (
                <>
                  <h3>{plural(collected, 'post')} collected, ready to analyze</h3>
                  <p>Next step: run an analysis to group them into the pain points people describe.</p>
                  {!demo && (
                    <div className="row">
                      <button className="btn btn-primary" disabled={busy('analyze')} onClick={() => run('analyze')}>Analyze {formatNumber(collected)} posts</button>
                      <button className="btn" disabled={busy('collect')} onClick={() => run('collect')}>Collect again</button>
                    </div>
                  )}
                </>
              ) : (
                <>
                  <h3>No analysis yet</h3>
                  <p>First collect posts from {niche.data.subreddits.map((s) => `r/${s}`).join(', ')}, then run an analysis to see the pain points people describe.</p>
                  {!demo && (
                    <div className="row">
                      <button className="btn" disabled={busy('collect')} onClick={() => run('collect')}>1. Collect posts</button>
                      <button className="btn btn-primary" disabled={busy('analyze')} onClick={() => run('analyze')}>2. Analyze</button>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
          <ThemeCards themes={themes.data} />
        </>
      )}
    </div>
  )
}

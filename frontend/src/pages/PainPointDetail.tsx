import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAnalysis, useNiche, usePainPointPosts, useTrends, type Bucket } from '../api/hooks'
import { CategoryChip } from '../components/CategoryChip'
import { StatTile } from '../components/StatTile'
import { TrendChart } from '../components/TrendChart'
import { formatDate, formatNumber, plainText, plural } from '../lib/format'
import { densify } from '../lib/trends'

export function PainPointDetail() {
  const { id = '', label = '' } = useParams()
  const [bucket, setBucket] = useState<Bucket>('week')
  const niche = useNiche(id)
  const analysis = useAnalysis(id)
  const trends = useTrends(id, label, bucket)
  const posts = usePainPointPosts(id, label)

  const point = analysis.data?.pain_points.find((p) => p.label === label)
  const items = posts.data?.pages.flatMap((p) => p.items) ?? []

  if (analysis.isPending) return <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
  if (!point) {
    return (
      <div className="card">
        <div className="empty">
          <h3>Pain point not found</h3>
          <p>It may not be in the latest analysis.</p>
          <Link className="btn" to={`/niches/${id}`}>Back to the dashboard</Link>
        </div>
      </div>
    )
  }

  return (
    <div className="stack">
      <div>
        <p className="crumbs">
          <Link to="/">Niches</Link> / <Link to={`/niches/${id}`}>{niche.data?.name ?? '…'}</Link> / {point.label}
        </p>
        <div className="row" style={{ gap: 12 }}>
          <h1 className="page-title">{point.label}</h1>
          <CategoryChip category={point.category} />
        </div>
      </div>

      <div className="tiles" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        <StatTile label="Mentions" value={formatNumber(point.mentions)} />
        <StatTile label="Severity" value={`${point.severity}/10`} />
        <StatTile label="Category" value={point.category} />
      </div>

      {trends.data && trends.data.length > 0 ? (
        <TrendChart data={densify(trends.data, bucket)} bucket={bucket} onBucket={setBucket} stale={trends.isPlaceholderData} />
      ) : (
        !trends.isPending && <div className="card"><div className="empty"><p>No trend data for this pain point yet.</p></div></div>
      )}

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Example posts</h2>
            <p className="card-sub">Newest first, linked to Reddit</p>
          </div>
        </div>
        {posts.isPending ? (
          <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
        ) : (
          items.map((p) => (
            <article className="post" key={p.id}>
              <a className="post-title" href={p.url} target="_blank" rel="noreferrer">{p.title}</a>
              <div className="post-meta">
                <span>r/{p.subreddit}</span>
                <span>{formatDate(p.created_utc)}</span>
                <span>{plural(p.score, 'point')}</span>
                <span>{plural(p.num_comments, 'comment')}</span>
              </div>
              {p.body && <p className="post-body">{plainText(p.body)}</p>}
              {p.top_comments[0] && <p className="quote">{plainText(p.top_comments[0].body).slice(0, 240)}</p>}
            </article>
          ))
        )}
        {posts.hasNextPage && (
          <div className="card-body" style={{ textAlign: 'center', borderTop: '1px solid var(--hairline)' }}>
            <button className="btn" disabled={posts.isFetchingNextPage} onClick={() => posts.fetchNextPage()}>
              {posts.isFetchingNextPage ? 'Loading…' : 'Load more'}
            </button>
          </div>
        )}
      </section>
    </div>
  )
}

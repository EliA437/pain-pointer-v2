import type { Themes } from '../api/hooks'
import { formatDate, plural } from '../lib/format'

export function ThemeCards({ themes }: { themes: Themes | null | undefined }) {
  return (
    <section>
      <div className="page-header" style={{ marginBottom: 12 }}>
        <div>
          <h2 className="card-title">Top themes</h2>
          <p className="card-sub">
            {themes ? `What people discussed on ${formatDate(`${themes.date}T12:00:00Z`)}` : 'The topics people are talking about today'}
          </p>
        </div>
      </div>
      {themes && themes.themes.length > 0 ? (
        <div className="themes">
          {themes.themes.map((t, i) => (
            <article key={t.title} className="card card-lift theme">
              <span className="theme-num">{String(i + 1).padStart(2, '0')}</span>
              <h3 className="theme-title">{t.title}</h3>
              <p className="theme-sum">{t.summary}</p>
              <span className="chip" style={{ alignSelf: 'flex-start' }}>{plural(t.post_count, 'post')}</span>
            </article>
          ))}
        </div>
      ) : (
        <div className="card">
          <div className="empty">
            <p>No themes yet. Collect recent posts, then choose “Update themes”.</p>
          </div>
        </div>
      )}
    </section>
  )
}

import type { Job } from '../api/hooks'
import { isActive } from '../api/hooks'

const NAMES: Record<Job['kind'], string> = {
  collect: 'Collecting posts',
  analyze: 'Analyzing',
  themes: 'Updating themes',
}

/** Progress bars for running jobs, plus an alert for any kind whose latest run failed. */
export function JobProgress({ jobs }: { jobs: Job[] }) {
  const running = jobs.filter(isActive)
  const latest = new Map<Job['kind'], Job>()
  for (const job of jobs) if (!latest.has(job.kind)) latest.set(job.kind, job) // jobs arrive newest first
  const failed = [...latest.values()].filter((j) => j.status === 'failed')
  if (running.length === 0 && failed.length === 0) return null

  return (
    <div className="stack" style={{ gap: 12 }} aria-live="polite">
      {running.length > 0 && (
        <div className="card progress-card">
          {running.map((job) => {
            const pct = job.total > 0 ? Math.min(100, Math.round((job.progress / job.total) * 100)) : 0
            return (
              <div className="progress-row" key={job.id}>
                <span className="progress-name">{NAMES[job.kind]}</span>
                <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={NAMES[job.kind]}>
                  <div className="progress-fill" style={{ width: `${job.status === 'queued' ? 0 : pct}%` }} />
                </div>
                <span className="progress-meta">{job.status === 'queued' ? 'Queued' : `${pct}%`}</span>
              </div>
            )
          })}
        </div>
      )}
      {failed.map((job) => (
        <div className="alert" key={job.id} role="alert">
          {NAMES[job.kind]} failed{job.error ? `: ${job.error}` : '.'}
        </div>
      ))}
    </div>
  )
}

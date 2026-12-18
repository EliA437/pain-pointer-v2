import type { Job } from '../api/hooks'
import { isActive, usePauseJob, useResumeJob } from '../api/hooks'

const RUNNING: Record<Job['kind'], string> = {
  collect: 'collecting posts',
  analyze: 'analyzing posts',
  themes: 'updating themes',
}

function QueueHelp({ job }: { job: Job }) {
  const q = job.queue
  const ahead = q?.ahead ?? 0
  const what = q?.running_kind ? RUNNING[q.running_kind] : null
  const where = q?.running_niche ? ` for “${q.running_niche}”` : ''
  return (
    <span className="help">
      <button type="button" className="help-btn" aria-label="Why is this queued?">?</button>
      <span className="help-pop" role="tooltip">
        <strong>Waiting for its turn</strong>
        <p>
          The worker runs one job at a time so we stay within the data source's rate limits and keep API costs
          predictable. Yours starts automatically as soon as the jobs ahead of it finish.
        </p>
        <p>
          {what
            ? <>Right now it is {what}{where}{q?.running_progress != null ? ` (${q.running_progress}% done)` : ''}.</>
            : 'The worker is picking up the next job.'}
          {ahead > 1 && <> {ahead - 1} more {ahead - 1 === 1 ? 'job is' : 'jobs are'} queued before yours.</>}
        </p>
        {q?.running_progress != null && <span className="mini-track"><i style={{ width: `${q.running_progress}%` }} /></span>}
      </span>
    </span>
  )
}

const NAMES: Record<Job['kind'], string> = {
  collect: 'Collecting posts',
  analyze: 'Analyzing',
  themes: 'Updating themes',
}

/** Progress bars for running jobs, plus an alert for any kind whose latest run failed. */
export function JobProgress({ jobs }: { jobs: Job[] }) {
  const pause = usePauseJob()
  const resume = useResumeJob()
  const running = jobs.filter((j) => isActive(j) || j.status === 'paused')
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
                  <div className={`progress-fill${job.status === 'paused' ? ' paused' : ''}`} style={{ width: `${job.status === 'queued' ? 0 : pct}%` }} />
                </div>
                <span className="progress-meta">
                  {job.status === 'queued' ? (
                    <span className="queue-note">
                      Queued{job.queue && job.queue.ahead > 0 ? ` · #${job.queue.ahead + 1}` : ''}
                      <QueueHelp job={job} />
                    </span>
                  ) : job.status === 'paused' ? (
                    <>
                      <span className="queue-note">Paused · {pct}%</span>
                      <button className="btn btn-sm" disabled={resume.isPending} onClick={() => resume.mutate(job.id)}>Resume</button>
                    </>
                  ) : job.pause_requested ? (
                    <span className="queue-note">Pausing…</span>
                  ) : (
                    <>
                      {pct}%
                      <button className="btn btn-ghost btn-sm" disabled={pause.isPending} onClick={() => pause.mutate(job.id)}>Pause</button>
                    </>
                  )}
                </span>
              </div>
            )
          })}
        </div>
      )}
      {(pause.error || resume.error) && (
        <div className="alert" role="alert">{(pause.error ?? resume.error)?.message}</div>
      )}
      {failed.map((job) => (
        <div className="alert" key={job.id} role="alert">
          {NAMES[job.kind]} failed{job.error ? `: ${job.error}` : '.'}
        </div>
      ))}
    </div>
  )
}

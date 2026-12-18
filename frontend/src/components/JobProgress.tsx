import type { Job } from '../api/hooks'
import { isActive, usePauseJob, useResumeJob } from '../api/hooks'
import { plural, timeAgo } from '../lib/format'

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

const DONE_NAMES: Record<Job['kind'], string> = {
  collect: 'Posts collected',
  analyze: 'Analysis complete',
  themes: 'Themes updated',
}

const KINDS: Job['kind'][] = ['collect', 'analyze', 'themes']

interface Counts {
  postCount?: number
  painPoints?: number
}

function doneNote(job: Job, { postCount, painPoints }: Counts): string {
  const when = job.finished_at ? timeAgo(job.finished_at) : ''
  const what =
    job.kind === 'collect' && postCount != null ? plural(postCount, 'post')
    : job.kind === 'analyze' && painPoints != null ? plural(painPoints, 'pain point')
    : 'Done'
  return when ? `${what} · ${when}` : what
}

/**
 * One row per kind of work, showing its latest state: a live bar while it runs, and a full
 * bar with a count once it's done, so it's obvious a step finished. Failures get an alert.
 */
export function JobProgress({ jobs, ...counts }: { jobs: Job[] } & Counts) {
  const pause = usePauseJob()
  const resume = useResumeJob()
  const latest = new Map<Job['kind'], Job>()
  for (const job of jobs) if (!latest.has(job.kind)) latest.set(job.kind, job) // newest first
  const rows = KINDS.map((k) => latest.get(k)).filter(
    (j): j is Job => j !== undefined && (isActive(j) || j.status === 'paused' || j.status === 'complete'),
  )
  const failed = [...latest.values()].filter((j) => j.status === 'failed')
  if (rows.length === 0 && failed.length === 0) return null

  return (
    <div className="stack" style={{ gap: 12 }} aria-live="polite">
      {rows.length > 0 && (
        <div className="card progress-card">
          {rows.map((job) => {
            const done = job.status === 'complete'
            const pct = done ? 100 : job.total > 0 ? Math.min(100, Math.round((job.progress / job.total) * 100)) : 0
            const name = done ? DONE_NAMES[job.kind] : NAMES[job.kind]
            return (
              <div className="progress-row" key={job.id}>
                <span className="progress-name">{name}</span>
                <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={name}>
                  <div className={`progress-fill${job.status === 'paused' ? ' paused' : ''}`} style={{ width: `${job.status === 'queued' ? 0 : pct}%` }} />
                </div>
                <span className="progress-meta">
                  {done ? (
                    <span className="done-note">{doneNote(job, counts)}</span>
                  ) : job.status === 'queued' ? (
                    <span className="queue-note">
                      Queued{job.queue && job.queue.ahead > 0 ? ` · #${job.queue.ahead + 1}` : ''}
                      <QueueHelp job={job} />
                    </span>
                  ) : job.status === 'paused' ? (
                    <>
                      <span className="queue-note">Cancelled · {pct}%</span>
                      <button className="btn btn-sm" disabled={resume.isPending} onClick={() => resume.mutate(job.id)}>Restart</button>
                    </>
                  ) : job.pause_requested ? (
                    <span className="queue-note">Cancelling…</span>
                  ) : (
                    <>
                      {pct}%
                      <button className="btn btn-ghost btn-sm" disabled={pause.isPending} onClick={() => pause.mutate(job.id)}>Cancel</button>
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

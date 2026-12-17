import type { Bucket, TrendPoint } from '../api/hooks'

export interface Point {
  period: string
  mentions: number
}

function next(ms: number, bucket: Bucket): number {
  const d = new Date(ms)
  if (bucket === 'month') d.setUTCMonth(d.getUTCMonth() + 1)
  else d.setUTCDate(d.getUTCDate() + (bucket === 'week' ? 7 : 1))
  return d.getTime()
}

/** The API only returns periods that had mentions; fill the gaps with zeros so the line is honest. */
export function densify(points: TrendPoint[], bucket: Bucket): Point[] {
  if (points.length === 0) return []
  const byTime = new Map(points.map((p) => [new Date(p.period).getTime(), p.mentions]))
  const times = [...byTime.keys()].sort((a, b) => a - b)
  const out: Point[] = []
  for (let t = times[0]; t <= times[times.length - 1]; t = next(t, bucket)) {
    out.push({ period: new Date(t).toISOString(), mentions: byTime.get(t) ?? 0 })
  }
  return out
}

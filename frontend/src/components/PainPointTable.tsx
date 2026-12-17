import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { PainPoint } from '../api/hooks'
import { CategoryChip } from './CategoryChip'

type Key = 'label' | 'category' | 'severity' | 'mentions'

export function PainPointTable({ nicheId, points }: { nicheId: string; points: PainPoint[] }) {
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: 'mentions', dir: -1 })
  const maxMentions = Math.max(1, ...points.map((p) => p.mentions))

  const rows = useMemo(() => {
    const { key, dir } = sort
    return [...points].sort((a, b) => {
      const x = a[key]
      const y = b[key]
      const cmp = typeof x === 'string' ? x.localeCompare(y as string) : (x as number) - (y as number)
      return cmp * dir || b.mentions - a.mentions
    })
  }, [points, sort])

  const header = (key: Key, text: string, numeric = false) => (
    <th className={numeric ? 'num' : undefined} aria-sort={sort.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'}>
      <button
        className="sort-btn"
        onClick={() => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : key === 'label' || key === 'category' ? 1 : -1 }))}
      >
        {text}
        <span aria-hidden="true">{sort.key === key ? (sort.dir === 1 ? '↑' : '↓') : ''}</span>
      </button>
    </th>
  )

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">Pain points</h2>
          <p className="card-sub">{points.length} problems people describe, from the most recent analysis</p>
        </div>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th className="rank">#</th>
            {header('label', 'Pain point')}
            {header('category', 'Category')}
            {header('severity', 'Severity')}
            {header('mentions', 'Mentions', true)}
          </tr>
        </thead>
        <tbody>
          {rows.map((p, i) => (
            <tr key={p.label}>
              <td className="rank">{i + 1}</td>
              <td className="cell-strong">
                <Link to={`/niches/${nicheId}/pain-points/${encodeURIComponent(p.label)}`}>{p.label}</Link>
              </td>
              <td><CategoryChip category={p.category} /></td>
              <td className="nowrap">
                <span className="meter" aria-hidden="true"><i style={{ width: `${p.severity * 10}%` }} /></span>
                <span style={{ fontVariantNumeric: 'tabular-nums' }}>{p.severity}/10</span>
              </td>
              <td className="num nowrap">
                <span className="meter" aria-hidden="true"><i style={{ width: `${(p.mentions / maxMentions) * 100}%` }} /></span>
                {p.mentions}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

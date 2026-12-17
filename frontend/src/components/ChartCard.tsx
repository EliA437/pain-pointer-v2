import { useState, type ReactNode } from 'react'

interface TableView {
  head: string[]
  rows: (string | number)[][]
}

interface Props {
  title: string
  subtitle?: string
  actions?: ReactNode
  table: TableView
  children: ReactNode
}

/** A chart with a table twin: every value is reachable without hovering or seeing color. */
export function ChartCard({ title, subtitle, actions, table, children }: Props) {
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">{title}</h2>
          {subtitle && <p className="card-sub">{subtitle}</p>}
        </div>
        <div className="row">
          {actions}
          <div className="seg" role="group" aria-label={`${title} view`}>
            <button aria-pressed={view === 'chart'} onClick={() => setView('chart')}>Chart</button>
            <button aria-pressed={view === 'table'} onClick={() => setView('table')}>Table</button>
          </div>
        </div>
      </div>
      {view === 'chart' ? (
        <div className="card-body">{children}</div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              {table.head.map((h, i) => (
                <th key={h} className={i > 0 ? 'num' : undefined}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, r) => (
              <tr key={r}>
                {row.map((cell, i) => (
                  <td key={i} className={i > 0 ? 'num' : undefined}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

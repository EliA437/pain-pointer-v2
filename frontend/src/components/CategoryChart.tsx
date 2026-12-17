import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { TooltipContentProps } from 'recharts'
import type { CategoryCount } from '../api/hooks'
import { categoryColor } from '../lib/categories'
import { formatNumber } from '../lib/format'
import { ChartCard } from './ChartCard'

const ROW = 38

function Tip({ active, payload }: TooltipContentProps) {
  const item = payload?.[0]?.payload as CategoryCount | undefined
  if (!active || !item) return null
  return (
    <div className="tooltip">
      <div className="tooltip-value">{formatNumber(item.mentions)} mentions</div>
      <div className="tooltip-label">
        {item.category} · {item.pain_points} pain point{item.pain_points === 1 ? '' : 's'}
      </div>
    </div>
  )
}

export function CategoryChart({ data }: { data: CategoryCount[] }) {
  const sorted = [...data].sort((a, b) => b.mentions - a.mentions)
  return (
    <ChartCard
      title="Mentions by category"
      subtitle="How often each kind of problem comes up"
      table={{
        head: ['Category', 'Mentions', 'Pain points'],
        rows: sorted.map((d) => [d.category, d.mentions, d.pain_points]),
      }}
    >
      <div role="img" aria-label={`Bar chart of mentions by category. ${sorted.map((d) => `${d.category}: ${d.mentions}`).join(', ')}`}>
        <ResponsiveContainer width="100%" height={sorted.length * ROW + 16}>
          <BarChart data={sorted} layout="vertical" margin={{ top: 4, right: 36, bottom: 4, left: 0 }} barCategoryGap={10}>
            <XAxis type="number" hide domain={[0, 'dataMax']} />
            <YAxis
              type="category"
              dataKey="category"
              width={112}
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#475467', fontSize: 13 }}
            />
            <Tooltip cursor={{ fill: '#f2f4f7' }} content={Tip} />
            <Bar dataKey="mentions" barSize={16} radius={[0, 4, 4, 0]} activeBar={{ fillOpacity: 0.78 }}>
              {sorted.map((d) => (
                <Cell key={d.category} fill={categoryColor(d.category)} />
              ))}
              <LabelList dataKey="mentions" position="right" fill="#101828" fontSize={12} fontWeight={600} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { DotItemDotProps } from 'recharts'
import type { TooltipContentProps } from 'recharts'
import type { Bucket } from '../api/hooks'
import { TREND_COLOR } from '../lib/categories'
import { formatDate, formatMonth, formatNumber, formatShortDate } from '../lib/format'
import type { Point } from '../lib/trends'
import { ChartCard } from './ChartCard'

const unit: Record<Bucket, string> = { day: 'Day', week: 'Week of', month: 'Month of' }
const tick = (bucket: Bucket) => (iso: string) => (bucket === 'month' ? formatMonth(iso) : formatShortDate(iso))

function makeTip(bucket: Bucket) {
  return function Tip({ active, payload }: TooltipContentProps) {
    const point = payload?.[0]?.payload as Point | undefined
    if (!active || !point) return null
    return (
      <div className="tooltip">
        <div className="tooltip-value">
          <span className="tooltip-key" style={{ background: TREND_COLOR }} />
          {formatNumber(point.mentions)} mention{point.mentions === 1 ? '' : 's'}
        </div>
        <div className="tooltip-label">
          {unit[bucket]} {formatDate(point.period)}
        </div>
      </div>
    )
  }
}

interface Props {
  data: Point[]
  bucket: Bucket
  onBucket: (b: Bucket) => void
  stale: boolean
}

export function TrendChart({ data, bucket, onBucket, stale }: Props) {
  const last = data.length - 1
  // Only the final point carries a dot and its value, so the endpoint is labeled and nothing else is.
  const endDot = (props: DotItemDotProps & { index?: number }) => {
    const { cx, cy, index, payload } = props
    if (index !== last || cx == null || cy == null) return <g key={`d${index}`} />
    return (
      <g key="end">
        <circle cx={cx} cy={cy} r={5} fill={TREND_COLOR} stroke="#fff" strokeWidth={2} />
        <text x={cx} y={cy - 12} textAnchor="middle" fontSize={12} fontWeight={600} fill="#101828">
          {(payload as Point).mentions}
        </text>
      </g>
    )
  }

  return (
    <ChartCard
      title="Mentions over time"
      subtitle="Posts matching this pain point"
      actions={
        <div className="seg" role="group" aria-label="Group by">
          {(['day', 'week', 'month'] as Bucket[]).map((b) => (
            <button key={b} aria-pressed={bucket === b} onClick={() => onBucket(b)}>
              {b[0].toUpperCase() + b.slice(1)}
            </button>
          ))}
        </div>
      }
      table={{
        head: ['Period', 'Mentions'],
        rows: data.map((p) => [formatDate(p.period), p.mentions]),
      }}
    >
      <div
        className={`chart-wrap${stale ? ' stale' : ''}`}
        role="img"
        aria-label={`Line chart of mentions per ${bucket}. ${data.map((p) => `${formatDate(p.period)}: ${p.mentions}`).join(', ')}`}
      >
        <ResponsiveContainer width="100%" height={280}>
          <AreaChart data={data} margin={{ top: 24, right: 24, bottom: 4, left: -12 }}>
            <CartesianGrid vertical={false} stroke="#eef0f3" />
            <XAxis
              dataKey="period"
              tickFormatter={tick(bucket)}
              tickLine={false}
              axisLine={{ stroke: '#e4e7ec' }}
              tick={{ fill: '#667085', fontSize: 12 }}
              minTickGap={24}
              tickMargin={8}
            />
            <YAxis
              allowDecimals={false}
              tickLine={false}
              axisLine={false}
              tick={{ fill: '#667085', fontSize: 12 }}
              width={44}
            />
            <Tooltip content={makeTip(bucket)} cursor={{ stroke: '#d0d5dd', strokeWidth: 1 }} />
            <Area
              type="monotone"
              dataKey="mentions"
              stroke={TREND_COLOR}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              fill={TREND_COLOR}
              fillOpacity={0.1}
              dot={endDot}
              activeDot={{ r: 5, fill: TREND_COLOR, stroke: '#fff', strokeWidth: 2 }}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  )
}

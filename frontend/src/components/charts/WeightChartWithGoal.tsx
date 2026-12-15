import {
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ReferenceArea,
  Label,
} from 'recharts'
import { format } from 'date-fns'
import { MAX_HORIZON_DAYS, type ObservedTrend } from '@/utils/goalEta'

export interface BmiOverlay {
  /** Shaded healthy band, in pounds. */
  healthyRange?: { low: number; high: number } | null
  /** Lines where overweight and obese begin, in pounds. */
  overweightFrom?: number | null
  obeseFrom?: number | null
}

export interface WeightChartWithGoalProps {
  data: { date: string; weight: number }[]
  height?: number
  goal?: number
  /** Reference bands drawn behind the series (FF-0085). */
  bmi?: BmiOverlay
  /** The fitted line from goalEta, drawn edge to edge (FF-0141). Null draws nothing. */
  trend?: ObservedTrend | null
}

/** One rendered x position: a real weigh-in, or a weekly point the trend line rides on. */
export interface ChartRow {
  /** 'YYYY-MM-DDTHH:mm:ss' — what the tooltip prints. */
  date: string
  /** Local-midnight ms; the x position on the numeric axis. */
  t: number
  /** Null on extension rows, which exist for the trend line alone. */
  weight: number | null
  trend: number | null
}

const DAY_MS = 86_400_000
const EXTENSION_STEP_DAYS = 7
const TICK_COUNT = 5

/** Local midnight ms for a 'YYYY-MM-DD' day; the chart must not shift by UTC. */
function dayMs(day: string): number {
  const [year, month, dayOfMonth] = day.split('-').map(Number)
  return new Date(year, (month ?? 1) - 1, dayOfMonth ?? 1).getTime()
}

function dayString(ms: number): string {
  const date = new Date(ms)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

/**
 * The rows the chart draws (FF-0141): the last 30 weigh-ins, then — when a selected overlay
 * (goal line, healthy-band start, overweight, obese) lies ahead of the fitted line — enough
 * weekly points for the line to run out to the day it crosses that threshold. The x domain
 * is exactly [first, last] of these rows, so with nothing selected ahead of the trend the
 * extents are the data's, unchanged. Pure and exported so the geometry is testable without
 * rendering recharts in jsdom.
 */
export function buildChartRows(
  data: { date: string; weight: number }[],
  trend: ObservedTrend | null | undefined,
  thresholds: Array<number | null | undefined>,
  horizonDays: number = MAX_HORIZON_DAYS
): { rows: ChartRow[]; xMin: number; xMax: number } {
  const rows: ChartRow[] = data.slice(-30).map((row) => {
    const day = row.date.slice(0, 10)
    return {
      date: row.date,
      t: dayMs(day),
      weight: row.weight,
      trend: trend ? trend.weightAt(day) : null,
    }
  })
  if (rows.length === 0) return { rows, xMin: 0, xMax: 0 }

  const lastT = rows[rows.length - 1].t
  let xMax = lastT
  if (trend) {
    let crossingT: number | null = null
    let crossingWeight = 0
    for (const value of thresholds) {
      if (typeof value !== 'number' || !Number.isFinite(value)) continue
      const day = trend.dayAtWeight(value)
      if (!day) continue
      const t = dayMs(day)
      // Only a meeting still ahead of the last weigh-in, and only inside the projection's
      // own horizon: a crossing two years out is not worth squashing the data for.
      if (t <= lastT || t > lastT + horizonDays * DAY_MS) continue
      if (crossingT === null || t > crossingT) {
        crossingT = t
        crossingWeight = value
      }
    }
    if (crossingT !== null) {
      const step = EXTENSION_STEP_DAYS * DAY_MS
      for (let t = lastT + step; t < crossingT; t += step) {
        const day = dayString(t)
        rows.push({ date: `${day}T00:00:00`, t, weight: null, trend: trend.weightAt(day) })
      }
      // The last row lands exactly on the crossing, so the line meets the threshold at the
      // axis edge instead of stopping short of it.
      rows.push({
        date: `${dayString(crossingT)}T00:00:00`,
        t: crossingT,
        weight: null,
        trend: crossingWeight,
      })
      xMax = crossingT
    }
  }
  return { rows, xMin: rows[0].t, xMax }
}

const formatYAxis = (value: number): string => value.toFixed(1)

const CustomTooltip = ({ active, payload }: { active?: boolean; payload?: Array<{ dataKey?: string | number; name: string; value: number; payload: { date: string } }> }) => {
  if (active && payload && payload.length) {
    // Extension rows carry the trend only (FF-0141); the tooltip quotes the weigh-in or
    // stays silent, never the fitted value in its place.
    const entry = payload.find((item) => item.dataKey === 'weight')
    if (!entry) return null
    const date = new Date(entry.payload.date)
    if (isNaN(date.getTime())) return null
    const formattedDate = format(date, 'MMM dd, yyyy')
    return (
      <div className="rounded-lg bg-white px-3 py-2 border border-[#e0e0e0]">
        <p className="text-sm font-medium" style={{ color: '#212121' }}>{formattedDate}</p>
        <p className="text-sm font-bold" style={{ color: '#185ADB' }}>
          {entry.value?.toFixed(1) ?? 'N/A'} lbs
        </p>
      </div>
    )
  }
  return null
}

export default function WeightChartWithGoal({ data, height = 180, goal, bmi, trend }: WeightChartWithGoalProps) {
  const { rows: chartData, xMin, xMax } = buildChartRows(data, trend, [
    goal,
    bmi?.healthyRange?.low,
    bmi?.overweightFrom,
    bmi?.obeseFrom,
  ])

  const yAxisDomain = (() => {
    const weights = chartData
      .map((row) => row.weight)
      .filter((weight): weight is number => typeof weight === 'number' && Number.isFinite(weight))
    if (weights.length === 0) return ['auto', 'auto']
    const dataMin = Math.min(...weights)
    const dataMax = Math.max(...weights)
    const overlayValues = [
      bmi?.healthyRange?.low,
      bmi?.healthyRange?.high,
      bmi?.overweightFrom,
      bmi?.obeseFrom,
    ].filter((value): value is number => typeof value === 'number' && Number.isFinite(value))

    if (goal !== undefined && goal !== null || overlayValues.length > 0) {
      const allValues = [
        ...weights,
        ...(goal !== undefined && goal !== null ? [goal] : []),
        ...overlayValues,
      ]
      const globalMin = Math.min(...allValues)
      const globalMax = Math.max(...allValues)
      const padding = Math.max((globalMax - globalMin) * 0.15, 1)
      return [globalMin - padding, globalMax + padding]
    }
    const padding = (dataMax - dataMin) * 0.15 || 2
    return [dataMin - padding, dataMax + padding]
  })()

  const tickValues = xMax === xMin
    ? [xMin]
    : Array.from({ length: TICK_COUNT }, (_, index) => xMin + ((xMax - xMin) * index) / (TICK_COUNT - 1))

  if (chartData.length === 0) {
    return (
      <div className="bg-white rounded-lg p-4 border border-[#e0e0e0]">
        <p className="text-sm" style={{ color: '#757575' }}>No weight data available</p>
      </div>
    )
  }

  return (
    <div className="bg-white rounded-lg p-4 border border-[#e0e0e0]">
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={chartData}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e0e0e0" />
          <XAxis
            type="number"
            dataKey="t"
            domain={[xMin, xMax]}
            ticks={tickValues}
            tickFormatter={(value) => format(new Date(Number(value)), 'MMM dd')}
            tick={{ fill: '#757575', fontSize: 11 }}
          />
          <YAxis
            tickFormatter={formatYAxis}
            tick={{ fill: '#757575', fontSize: 11 }}
            domain={yAxisDomain}
          />
          <Tooltip content={<CustomTooltip />} />
          {bmi?.healthyRange && (
              <ReferenceArea
                y1={bmi.healthyRange.low}
                y2={bmi.healthyRange.high}
                fill="#22c55e"
                fillOpacity={0.12}
                stroke="none"
                ifOverflow="hidden"
              />
            )}
            {typeof bmi?.overweightFrom === 'number' && (
              <ReferenceLine
                y={bmi.overweightFrom}
                stroke="#f59e0b"
                strokeDasharray="4 4"
                ifOverflow="hidden"
              >
                <Label value="Overweight" position="insideTopRight" fill="#b45309" fontSize={10} />
              </ReferenceLine>
            )}
            {typeof bmi?.obeseFrom === 'number' && (
              <ReferenceLine
                y={bmi.obeseFrom}
                stroke="#ef4444"
                strokeDasharray="4 4"
                ifOverflow="hidden"
              >
                <Label value="Obese" position="insideTopRight" fill="#b91c1c" fontSize={10} />
              </ReferenceLine>
            )}
          {goal && (
            <ReferenceLine y={goal} stroke="#22c55e" strokeDasharray="5 5">
              <Label value="Goal" position="right" fill="#22c55e" fontSize={11} />
            </ReferenceLine>
          )}
          <Area
            type="monotone"
            dataKey="weight"
            stroke="#185ADB"
            strokeWidth={2}
            fill="none"
            activeDot={{ r: 5, stroke: '#185ADB', strokeWidth: 2 }}
            aria-label="Weight trend"
          />
          {trend && (
            <Line
              type="linear"
              dataKey="trend"
              stroke="#9e9e9e"
              strokeWidth={1.5}
              strokeDasharray="5 4"
              dot={false}
              activeDot={false}
              isAnimationActive={false}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}
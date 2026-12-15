import { buildChartRows } from '@/components/charts/WeightChartWithGoal'
import { observedTrend } from '@/utils/goalEta'

// FF-0141: the trend line rides the rendered rows, and the x axis extends only as far as a
// selected overlay's threshold lies ahead of the line. Geometry tested here, not by
// rendering recharts in jsdom.

const NOW = new Date(2026, 11, 14) // local midnight, Dec 14 2026

/** A history losing exactly 1 lb/week, ending at 242 on the last rendered day. */
const DATA = [56, 49, 42, 35, 28, 21, 14, 7, 0].map((daysAgo) => {
  const date = new Date(NOW.getTime() - daysAgo * 86_400_000)
  const day = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
  return { date: `${day}T00:00:00`, weight: 242 + daysAgo / 7 }
})

const TREND = observedTrend(
  DATA.map((row) => ({ weight: row.weight, recorded_at: row.date })),
  NOW
)

function dayMs(day: string): number {
  const [year, month, dayOfMonth] = day.split('-').map(Number)
  return new Date(year, month - 1, dayOfMonth).getTime()
}

describe('chart rows and the extended x axis (FF-0141)', () => {
  it('keeps the data extents when nothing is selected ahead of the trend', () => {
    const { rows, xMin, xMax } = buildChartRows(DATA, TREND, [null, null, null, null])

    expect(rows.map((row) => row.weight)).toEqual(DATA.map((row) => row.weight))
    expect(xMin).toBe(dayMs('2026-10-19'))
    expect(xMax).toBe(dayMs('2026-12-14'))
    // every rendered row carries a fitted value, so the line spans min to max x
    expect(rows.every((row) => typeof row.trend === 'number')).toBe(true)
  })

  it('extends x to the day the trend meets a selected threshold', () => {
    // 242 -> 220 at 1 lb/week is 22 weeks out: 2027-05-17.
    const { rows, xMax } = buildChartRows(DATA, TREND, [220])

    expect(xMax).toBe(dayMs('2027-05-17'))
    const extension = rows.filter((row) => row.weight === null)
    expect(extension.length).toBeGreaterThan(20)
    expect(extension.every((row) => typeof row.trend === 'number')).toBe(true)
    // the last row lands on the crossing, so the line meets the threshold at the axis edge
    const last = rows[rows.length - 1]
    expect(last.t).toBe(xMax)
    expect(last.trend).toBe(220)
  })

  it('ignores a threshold already met, or beyond the horizon', () => {
    // The trend passed 250 before the last weigh-in.
    expect(buildChartRows(DATA, TREND, [250]).xMax).toBe(dayMs('2026-12-14'))
    // 100 lbs down is 994 days out, past the projection's own horizon.
    expect(buildChartRows(DATA, TREND, [100]).xMax).toBe(dayMs('2026-12-14'))
    // A crossing inside the horizon but past a deliberately tiny one is not drawn either.
    expect(buildChartRows(DATA, TREND, [220], 100).xMax).toBe(dayMs('2026-12-14'))
  })

  it('draws no line and extends nothing without a fit', () => {
    const { rows, xMax } = buildChartRows(DATA, null, [220])

    expect(rows.every((row) => row.trend === null)).toBe(true)
    expect(xMax).toBe(dayMs('2026-12-14'))
  })

  it('extends to the furthest selected threshold when several are on', () => {
    // 220 meets at 22 weeks, 210 at 32; the axis must cover both meetings.
    expect(buildChartRows(DATA, TREND, [220, 210]).xMax).toBe(dayMs('2027-07-26'))
  })
})
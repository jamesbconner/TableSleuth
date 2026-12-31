import { useState, type PointerEvent } from 'react'
import type { TrendPoint } from '@/api/types'
import { useTrend } from '@/hooks/useInspection'
import { formatBytes, formatCount } from '@/utils/format'
import { stepLine } from '@/utils/trend'

const SMALL = 'text-xs text-gray-600 dark:text-gray-400'
// With more versions than this, the dots would hide the line.
const MOST_DOTS = 40

interface Measure {
  name: string
  field: 'bytes' | 'rows' | 'stored_rows' | 'data_files' | 'delete_files'
  format: (value: number | null) => string
}

function measuresOf(points: TrendPoint[]): Measure[] {
  // Rows with and without deletes are never mixed in one line.
  const exact = points.every((each) => each.rows !== null || each.stored_rows === null)
  const found: Measure[] = [
    { name: 'Size', field: 'bytes', format: formatBytes },
    exact
      ? { name: 'Rows', field: 'rows', format: formatCount }
      : { name: 'Rows before deletes', field: 'stored_rows', format: formatCount },
    { name: 'Data files', field: 'data_files', format: formatCount },
  ]
  if (points.some((each) => each.delete_files)) {
    found.push({ name: 'Delete files', field: 'delete_files', format: formatCount })
  }
  return found
}

interface ChartProps {
  measure: Measure
  points: TrendPoint[]
  /** Where each point is, from 0 to 100. */
  places: number[]
  chosen: number | null
  onChoose: (index: number | null) => void
}

function Chart({ measure, points, places, chosen, onChoose }: ChartProps) {
  const { name, field, format } = measure
  const values = points.map((each) => each[field])
  const known = values.filter((each) => each !== null)
  if (known.length === 0) return null
  const last = values.length - 1
  const most = Math.max(...known)
  const height = (value: number) => (most === 0 ? 0 : (value / most) * 100)
  const summary = `${name}: from ${format(known[0])} to ${format(known[known.length - 1])}, at most ${format(most)}`

  function choose(event: PointerEvent<HTMLDivElement>) {
    const { left, width } = event.currentTarget.getBoundingClientRect()
    const place = ((event.clientX - left) / width) * 100
    const distances = places.map((each) => Math.abs(each - place))
    onChoose(distances.indexOf(Math.min(...distances)))
  }

  return (
    <div role="img" aria-label={summary}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-gray-900 dark:text-gray-100">{name}</span>
        <span className="text-sm text-gray-900 tabular-nums dark:text-gray-100">
          {format(values[chosen ?? last])}
        </span>
      </div>
      {/* Reacts a little outside the lines too. */}
      <div
        className="mt-1 cursor-crosshair px-1 pt-1"
        onPointerMove={choose}
        onPointerDown={choose}
        onPointerLeave={() => onChoose(null)}
      >
        <div className="relative h-24 border-t border-b border-t-gray-200 dark:border-t-gray-700">
          <svg
            className="absolute inset-0 h-full w-full overflow-visible"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
          >
            <path
              d={stepLine(places, values, most)}
              fill="none"
              stroke="var(--color-ocean-500)"
              strokeWidth={2}
              strokeLinejoin="round"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          {chosen !== null && (
            <div
              className="absolute inset-y-0 w-px bg-gray-400 dark:bg-gray-500"
              style={{ left: `${places[chosen]}%` }}
            />
          )}
          {values.map((value, index) => {
            const visible = values.length <= MOST_DOTS || index === last || index === chosen
            if (value === null || !visible) return null
            return (
              <div
                key={points[index].snapshot_id}
                className={`absolute -mb-1 -ml-1 h-2 w-2 rounded-full bg-[var(--color-ocean-500)] ${index === chosen ? 'ring-2 ring-gray-900 dark:ring-gray-100' : ''}`}
                style={{ left: `${places[index]}%`, bottom: `${height(value)}%` }}
              />
            )
          })}
        </div>
      </div>
      <p className={`mt-1 tabular-nums ${SMALL}`}>Highest: {format(most)}</p>
    </div>
  )
}

function hasTotals(point: TrendPoint): boolean {
  return point.bytes !== null || point.data_files !== null
}

function placesOf(points: TrendPoint[]): number[] {
  const times = points.map((each) => Date.parse(each.committed_at))
  const start = Math.min(...times)
  const span = Math.max(...times) - start
  return times.map((each) => (span === 0 ? 50 : ((each - start) / span) * 100))
}

interface Props {
  id: number
  names: 'versions' | 'snapshots'
}

/** How the table's totals changed. The history below has the same numbers as a table. */
export function Trends({ id, names }: Props) {
  const { data, error } = useTrend(id)
  const [chosen, setChosen] = useState<number | null>(null)
  if (error) {
    return (
      <p role="alert" className={`mt-3 ${SMALL}`}>
        The charts could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data || data.points.filter(hasTotals).length < 2) return null
  // Nothing can be drawn before the first totals. The end stays, because it is called "Now".
  const points = data.points.slice(data.points.findIndex(hasTotals))
  const places = placesOf(points)
  // The history can get shorter while something is chosen.
  const shown = chosen !== null && chosen < points.length ? chosen : null
  const { committed_at: time, snapshot_id: version } = points[shown ?? points.length - 1]
  const gaps = !points.every(hasTotals)

  return (
    <section aria-labelledby="trends" className="card mt-3 px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 id="trends" className="text-sm font-medium text-gray-900 dark:text-gray-100">
          Over time
        </h3>
        <p className={`tabular-nums ${SMALL}`}>
          {shown === null ? 'Now' : names === 'versions' ? `Version ${version}` : 'Snapshot'},
          written {new Date(time).toLocaleString()}
        </p>
      </div>
      <div className="mt-3 grid gap-x-8 gap-y-4 sm:grid-cols-2">
        {measuresOf(points).map((measure) => (
          <Chart
            key={measure.field}
            measure={measure}
            points={points}
            places={places}
            chosen={shown}
            onChoose={setChosen}
          />
        ))}
      </div>
      <p className={`mt-3 ${SMALL}`}>
        From {new Date(points[0].committed_at).toLocaleDateString()} to{' '}
        {new Date(points[points.length - 1].committed_at).toLocaleDateString()}, along the {names}{' '}
        that lead to the current one.
        {data.total > data.points.length &&
          ` These are the newest ${formatCount(data.points.length)} of ${formatCount(data.total)}.`}
        {gaps && ` Gaps are ${names} without totals.`}
      </p>
    </section>
  )
}

import type { Measured, SpeedKind, SpeedTest } from '@/api/types'
import { TwoVersions } from '@/components/TwoVersions'
import { Foldout } from '@/components/ui/Foldout'
import { deletedRows } from '@/utils/compare'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const SMALL = 'text-xs text-gray-600 dark:text-gray-400'
const NUMBER = 'px-4 py-2 text-right tabular-nums whitespace-nowrap'
const HEAD = 'px-4 py-2 font-medium'
const ABOUT = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 2 })
const SHORT = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 3 })

function formatTime(ms: number): string {
  return ms < 1000 ? `${SHORT.format(ms)} ms` : `${SHORT.format(ms / 1000)} s`
}

const limits = ({ times_ms: times }: Measured) => [Math.min(...times), Math.max(...times)]

/** What the test found, in one sentence. */
function verdict({ before, after, faster }: SpeedTest['results']): string {
  if (faster === null) return 'No clear difference: it could be chance'
  const [slow, fast] = faster === 'after' ? [before, after] : [after, before]
  const times = ABOUT.format(slow.median_ms / fast.median_ms)
  const name = faster === 'after' ? 'After' : 'Before'
  return times === '1' ? `${name} is slightly faster` : `${name} is about ${times} times as fast`
}

/** What was counted less in the faster version. Nothing else can be said about the cause. */
function reasons(test: SpeedTest): string | null {
  const { faster } = test.results
  if (faster === null) return null
  const slower = faster === 'after' ? 'before' : 'after'
  const [fast, slow] = [test.results[faster], test.results[slower]]
  const counted: [string, number | null, number | null][] = [
    ['fewer files', fast.files, slow.files],
    ['less data', fast.bytes, slow.bytes],
    ['fewer requests', fast.requests, slow.requests],
    ['fewer deletes', deletedRows(test[faster]), deletedRows(test[slower])],
  ]
  const less = counted
    .filter(([, some, more]) => some !== null && more !== null && some < more)
    .map(([name]) => name)
  if (less.length === 0) return 'Nothing that was counted explains it.'
  const last = less.pop()
  return `It has ${less.length ? `${less.join(', ')} and ` : ''}${last} to read.`
}

/** One dot for each run, on the same scale for both versions. */
function Times({ name, measured, longest }: { name: string; measured: Measured; longest: number }) {
  const [least, most] = limits(measured)
  return (
    <div className="flex items-center gap-3 text-xs">
      <span className="w-12 text-gray-600 dark:text-gray-400">{name}</span>
      <span aria-hidden className="relative mr-1.5 h-4 flex-1">
        <span className="absolute inset-x-0 top-1/2 border-t" />
        {measured.times_ms.map((time, index) => (
          <span
            key={index}
            title={formatTime(time)}
            className="absolute top-1/2 size-2.5 -translate-1/2 rounded-full bg-[var(--color-ocean-500)] opacity-60"
            style={{ left: `${(100 * time) / longest}%` }}
          />
        ))}
      </span>
      <span className="w-32 text-right text-gray-700 tabular-nums dark:text-gray-300">
        {formatTime(least)} to {formatTime(most)}
      </span>
    </div>
  )
}

function question({ kind, inputs }: SpeedTest, kinds: SpeedKind[]) {
  const label = kinds.find((each) => each.name === kind)?.label ?? kind
  const { column, comparison, value } = inputs
  return (
    <>
      {label}:{' '}
      <span className="font-mono text-xs break-all">
        {column}
        {comparison && ` ${comparison} ${value === '' ? 'empty text' : value}`}
      </span>
    </>
  )
}

interface Props {
  id: number
  test: SpeedTest
  kinds: SpeedKind[]
  format: 'iceberg' | 'delta'
}

/** Everything that was measured, below what it means. */
function Measurements({ test, kinds, format }: Omit<Props, 'id'>) {
  const { before, after } = test.results
  const kind = kinds.find((each) => each.name === test.kind)
  const isDelta = format === 'delta'
  const longest = Math.max(...before.times_ms, ...after.times_ms)
  const rows: [name: string, before: string, after: string][] = [
    ['Middle time', formatTime(before.median_ms), formatTime(after.median_ms)],
    ['Files read', formatCount(before.files), formatCount(after.files)],
    ['Row groups read', formatCount(before.row_groups), formatCount(after.row_groups)],
    ['Data read', formatBytes(before.bytes), formatBytes(after.bytes)],
    ['Requests to storage', formatCount(before.requests), formatCount(after.requests)],
    [
      'Deleted rows in the version',
      formatCount(deletedRows(test.before)),
      formatCount(deletedRows(test.after)),
    ],
    [kind?.answer ?? 'Result', formatCount(before.answer), formatCount(after.answer)],
  ]
  return (
    <>
      <div className="mt-3 space-y-1">
        <Times name="Before" measured={before} longest={longest} />
        <Times name="After" measured={after} longest={longest} />
      </div>
      <table className="mt-3 w-full text-gray-700 dark:text-gray-300">
        <thead className="border-b text-right text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={`${HEAD} pl-0 text-left`}>Measured</th>
            <th className={HEAD}>Before</th>
            <th className={`${HEAD} pr-0`}>After</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map(([name, first, second]) => (
            <tr key={name}>
              <th scope="row" className="py-2 text-left font-normal">
                {name}
              </th>
              <td className={NUMBER}>{first}</td>
              <td className={`${NUMBER} pr-0`}>{second}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-gray-600 dark:text-gray-400">
        {before.times_ms.length} runs each, {new Date(test.created_at).toLocaleString()},{' '}
        {test.engine}
        {isDelta && '. DuckDB doesn’t count what it reads of Delta’s log'}
      </p>
    </>
  )
}

function Meaning({ test }: { test: SpeedTest }) {
  return (
    <>
      <p className={NOTE}>{reasons(test)}</p>
      {!test.results.same_answer && (
        <p className={`mt-1 ${NOTE}`}>
          The two versions gave different results, so a part of the difference can come from the
          data itself.
        </p>
      )}
    </>
  )
}

/** What one speed test measured. The page already says which versions these are. */
export function SpeedResult(result: Omit<Props, 'id'>) {
  const { test, kinds } = result
  return (
    <article aria-labelledby={`test-${test.id}`} className="card px-4 py-3 text-sm">
      <h3 id={`test-${test.id}`} className="text-gray-700 dark:text-gray-300">
        {question(test, kinds)}
      </h3>
      <p className="mt-1 text-base font-medium text-gray-900 dark:text-gray-100">
        {verdict(test.results)}
      </p>
      <Meaning test={test} />
      <Measurements {...result} />
    </article>
  )
}

interface FoldedProps extends Props {
  /** Whether the page already says which versions these are. */
  versionsAreKnown: boolean
}

/** An earlier speed test: what it found in a few words, and the rest when it is opened. */
export function FoldedSpeedResult({ id, versionsAreKnown, ...result }: FoldedProps) {
  const { test, kinds } = result
  const summary = (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 id={`test-${test.id}`} className="text-gray-700 dark:text-gray-300">
          {question(test, kinds)}
        </h3>
        <time dateTime={test.created_at} className={SMALL}>
          {new Date(test.created_at).toLocaleString()}
        </time>
      </div>
      <p className="font-medium text-gray-900 dark:text-gray-100">{verdict(test.results)}</p>
      {!versionsAreKnown && (
        <p className={SMALL}>
          Before <span className="font-mono break-all">{test.before.snapshot_id}</span>, after{' '}
          <span className="font-mono break-all">{test.after.snapshot_id}</span>
        </p>
      )}
    </>
  )
  return (
    <article aria-labelledby={`test-${test.id}`} className="text-sm">
      <Foldout summary={summary}>
        <Meaning test={test} />
        {!versionsAreKnown && (
          <TwoVersions id={id} before={test.before} after={test.after} className="rounded border" />
        )}
        <Measurements {...result} />
      </Foldout>
    </article>
  )
}

import type { ReactNode } from 'react'
import type { Version3 as Result } from '@/api/types'
import { Badge, type Tone } from '@/components/ui/Badge'
import { Command } from '@/components/ui/Command'
import { TextLink } from '@/components/ui/TextLink'
import { useVersion3 } from '@/hooks/useSchema'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const TABLE = 'card mt-3 w-full text-sm text-gray-700 dark:text-gray-300'
const HEAD = 'px-4 py-2 text-left font-medium'
const CELL = 'px-4 py-2.5 align-top'

type Engine = Result['engines'][number]
type Writer = Result['writers'][number]

const SUPPORT: Record<Engine['support'], [Tone, string]> = {
  yes: ['seafoam', 'Yes'],
  partly: ['neutral', 'Partly'],
  no: ['ember', 'No'],
}

function day(time: string): string {
  return new Date(time).toLocaleDateString()
}

function Point({ title, children }: { title: string; children: ReactNode }) {
  return (
    <li className="px-4 py-3 text-sm">
      <p className="font-medium text-gray-900 dark:text-gray-100">{title}</p>
      <p className={`mt-0.5 max-w-prose ${NOTE}`}>{children}</p>
    </li>
  )
}

function Before({ result }: { result: Result }) {
  const { engines, equality_deletes: equality } = result
  const lost = engines.filter((each) => each.may_have_written && each.support === 'no')
  return (
    <section className="mt-6" aria-labelledby="before">
      <h3 id="before" className={HEADING}>
        Before you upgrade
      </h3>
      <ul className="card mt-3 divide-y">
        <Point title="It can’t be undone">
          The Iceberg format has no way back to version 2. Databricks can restore an older version
          of its own tables, without what was written since. So every program that uses this table
          has to know version 3 first.
        </Point>
        {lost.length > 0 && (
          <Point title="A program that writes this table may lose it">
            Its history looks like {lost.map((each) => each.name).join(' or ')} wrote to it, and{' '}
            {lost.length === 1 ? 'it can’t' : 'they can’t'} use version 3. See who wrote it, below.
          </Point>
        )}
        {engines
          .filter((each) => each.here.length > 0)
          .map((each) => (
            <Point key={each.name} title={`${each.name} could not use this table`}>
              {each.here.join('. ')}.
            </Point>
          ))}
        {!!equality && (
          <Point title="It has equality deletes">
            They stay valid. But version 3 can’t follow a row that is changed through them, which is
            one of the reasons to upgrade. Compacting the table with its deletes removes them.
          </Point>
        )}
      </ul>
    </section>
  )
}

function positionDeletes(count: number | null): string {
  if (count === null) return 'The table doesn’t say whether it has position deletes.'
  if (count === 0) return 'This table has no position deletes now.'
  return `The ${formatCount(count)} position deletes that this table has stay valid. They move into a deletion vector when more rows of the same data file are deleted, or when the table is compacted.`
}

function Changes({ result }: { result: Result }) {
  return (
    <section className="mt-6" aria-labelledby="changes">
      <h3 id="changes" className={HEADING}>
        What changes
      </h3>
      <ul className="card mt-3 divide-y">
        <Point title="Data files stay as they are">
          The upgrade only writes new metadata, so it is quick at any size.
        </Point>
        <Point title="New deletes are stored in deletion vectors">
          There is at most one for each data file, so readers have less to put together.{' '}
          {positionDeletes(result.position_deletes)}
        </Point>
        <Point title="Rows can be followed through changes">
          Each row gets a number with the first write after the upgrade. What happened to rows
          before that stays unknown.
        </Point>
        <Point title="Columns can have more">
          Default values, and the types variant, geometry, geography and timestamps in nanoseconds.
          An engine that has version 3 doesn’t always have these too.
        </Point>
      </ul>
    </section>
  )
}

function Writers({ writers }: { writers: Writer[] }) {
  if (writers.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="writers">
      <h3 id="writers" className={HEADING}>
        Who wrote this table
      </h3>
      <table className={TABLE}>
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={HEAD}>Program</th>
            <th className={`${HEAD} hidden sm:table-cell`}>Iceberg library</th>
            <th className={HEAD}>Snapshots</th>
            <th className={HEAD}>Last</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {writers.map((each) => (
            <tr key={`${each.name} ${each.library}`}>
              <th scope="row" className={`${CELL} text-left font-normal`}>
                {each.name ?? 'It doesn’t say'}
              </th>
              <td className={`${CELL} hidden sm:table-cell`}>{each.library ?? 'Not named'}</td>
              <td className={`${CELL} tabular-nums`}>{formatCount(each.versions)}</td>
              <td className={`${CELL} whitespace-nowrap`}>{day(each.last_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function EngineRow({ engine }: { engine: Engine }) {
  const [tone, label] = SUPPORT[engine.support]
  const notes = [...(engine.since ? [`From ${engine.since}`] : []), ...engine.limits]
  return (
    <tr>
      <th scope="row" className={`${CELL} text-left font-normal`}>
        <TextLink to={engine.source} target="_blank" rel="noreferrer">
          {engine.name}
        </TextLink>
        {engine.may_have_written && (
          <span className="block text-xs text-gray-600 dark:text-gray-400">
            May have written this table
          </span>
        )}
      </th>
      <td className={CELL}>
        <Badge tone={tone}>{label}</Badge>
      </td>
      <td className={CELL}>
        {notes.length > 0 && `${notes.join('. ')}.`}
        {engine.here.map((each) => (
          <p key={each} className="text-gray-900 dark:text-gray-100">
            {each}.
          </p>
        ))}
      </td>
    </tr>
  )
}

function Engines({ result }: { result: Result }) {
  // Those that seem to use the table come first.
  const engines = [
    ...result.engines.filter((each) => each.may_have_written),
    ...result.engines.filter((each) => !each.may_have_written),
  ]
  // A date without a time would be read as UTC, and could show the day before.
  const checked = new Date(`${result.checked_on}T00:00:00`).toLocaleDateString()
  return (
    <section className="mt-6" aria-labelledby="engines">
      <h3 id="engines" className={HEADING}>
        Who can use version 3
      </h3>
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        This is what each program’s maker or AWS wrote, as read on {checked}. TableSleuth didn’t try
        it, and it changes often, so look at the documentation again before you decide.
      </p>
      <table className={TABLE}>
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={HEAD}>Program</th>
            <th className={HEAD}>Version 3</th>
            <th className={HEAD}>Details</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {engines.map((each) => (
            <EngineRow key={each.name} engine={each} />
          ))}
        </tbody>
      </table>
    </section>
  )
}

function Found({ result }: { result: Result }) {
  const upgraded = result.format_version >= 3
  return (
    <>
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        {upgraded
          ? `This table already has version ${result.format_version} of the Iceberg format.`
          : `This table has version ${result.format_version} of the Iceberg format. Nothing forces you to upgrade it.`}
      </p>
      {!upgraded && (
        <>
          <Before result={result} />
          <Changes result={result} />
        </>
      )}
      <Writers writers={result.writers} />
      <Engines result={result} />
      {!upgraded && result.command && (
        <section className="mt-6" aria-labelledby="upgrade">
          <h3 id="upgrade" className={HEADING}>
            To upgrade
          </h3>
          <p className={`mt-1 max-w-prose ${NOTE}`}>
            Try it on a copy of the table first. TableSleuth never changes a table, so you run this
            yourself, with the table’s name in your Spark.
          </p>
          <Command text={result.command} />
        </section>
      )}
    </>
  )
}

/** What version 3 of the Iceberg format would change for a table. */
export function Version3({ id }: { id: number }) {
  const { data, error } = useVersion3(id)
  return (
    <section className="mt-6" aria-labelledby="version-3">
      <h2 id="version-3" className={HEADING}>
        Iceberg version 3
      </h2>
      {error && (
        <p role="alert" className={`mt-1 ${NOTE}`}>
          This could not be loaded ({error.message}).
        </p>
      )}
      {data === undefined && !error && <p className={`mt-1 ${NOTE}`}>Loading…</p>}
      {data === null && <p className={`mt-1 ${NOTE}`}>Inspect the table first to see this.</p>}
      {data && <Found result={data} />}
    </section>
  )
}

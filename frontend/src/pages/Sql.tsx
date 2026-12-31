import { useState, type FormEvent } from 'react'
import type { ConsoleEntry, ConsoleState, ConsoleTable, LibraryTable } from '@/api/types'
import { ConsoleAnswer } from '@/components/ConsoleAnswer'
import { ConsoleTables } from '@/components/ConsoleTables'
import { LargeRead } from '@/components/LargeRead'
import { Button } from '@/components/ui/Button'
import { useConsole, useRunQuery, useVersions } from '@/hooks/useConsole'
import { useTables } from '@/hooks/useLibrary'
import { downloadOfAll, wrongNames } from '@/utils/consoleTables'
import { isLarge } from '@/utils/download'
import { formatCount } from '@/utils/format'
import { PageHeading } from '@/components/ui/PageHeading'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-3 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

function TurnedOff() {
  return (
    <div className={`mt-3 max-w-prose space-y-2 ${NOTE}`}>
      <p>The console is turned off. It lets you run your own SELECT on tables from the library.</p>
      <p>
        To turn it on, put <code className="font-mono">SQL_CONSOLE=true</code> in your{' '}
        <code className="font-mono">.env</code> file and start TableSleuth again. Anyone who can
        open this app can then use it, so also give TableSleuth an AWS profile that may only read.
      </p>
    </div>
  )
}

function Earlier({
  queries,
  onChoose,
}: {
  queries: ConsoleEntry[]
  onChoose: (entry: ConsoleEntry) => void
}) {
  if (queries.length === 0) return null
  return (
    <section className="mt-8" aria-labelledby="earlier">
      <h2 id="earlier" className={HEADING}>
        Earlier queries
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        The last 50 are stored in TableSleuth’s database, with any values that you wrote in them.
        Results are only kept for an hour.
      </p>
      <ul className="card mt-3 divide-y">
        {queries.map((entry) => (
          <li key={entry.id}>
            <button
              type="button"
              className="block w-full px-4 py-2.5 text-left hover:bg-gray-50 dark:hover:bg-gray-800"
              onClick={() => onChoose(entry)}
            >
              <span className="block truncate font-mono text-xs text-gray-900 dark:text-gray-100">
                {entry.sql}
              </span>
              <span className="mt-0.5 block text-xs text-gray-600 dark:text-gray-400">
                {new Date(entry.created_at).toLocaleString()}
                {entry.tables.length > 0 &&
                  `, on ${entry.tables.map((each) => each.name).join(', ')}`}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Editor({ state, tables }: { state: ConsoleState; tables: LibraryTable[] }) {
  const [sql, setSql] = useState('')
  const [picked, setPicked] = useState<ConsoleTable[]>([])
  const [asking, setAsking] = useState(false)
  const [shown, setShown] = useState<number>()
  const run = useRunQuery()
  const versions = useVersions(picked.map((each) => each.table_id))

  // A table that was just added gets its current version when the versions are there.
  const chosen = picked.map((each) => {
    const known = versions.get(each.table_id)
    const current = known?.find((one) => one.is_current) ?? known?.[0]
    return { ...each, snapshot_id: each.snapshot_id || (current?.snapshot_id ?? '') }
  })
  const notInspected = chosen.filter(
    (each) => !each.snapshot_id && versions.get(each.table_id)?.length === 0,
  )
  const wrong = wrongNames(chosen.map((each) => each.name))
  const ready = sql.trim() !== '' && !wrong && chosen.every((each) => each.snapshot_id)
  const download = downloadOfAll(chosen, tables, versions)

  function begin() {
    setAsking(false)
    run.mutate(
      { sql, tables: chosen },
      { onSuccess: (task) => setShown(Number(task.arguments.query_id)) },
    )
  }

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!ready || run.isPending) return
    if (isLarge(download)) setAsking(true)
    else begin()
  }

  function choose(entry: ConsoleEntry) {
    setSql(entry.sql)
    setPicked(entry.tables)
    setShown(entry.id)
    setAsking(false)
    run.reset()
    window.scrollTo({ top: 0 })
  }

  return (
    <>
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        Runs one SELECT with DuckDB on tables from the library, and changes nothing. It returns up
        to {formatCount(state.rows)} rows and may take {state.seconds} seconds. Write{' '}
        <code className="font-mono">DESCRIBE name</code> to see a table’s columns.
      </p>
      <form onSubmit={submit} onChange={() => setAsking(false)}>
        <ConsoleTables
          chosen={chosen}
          tables={tables}
          versions={versions}
          onChange={(changed) => {
            setAsking(false)
            setPicked(changed)
          }}
        />
        {notInspected.length > 0 && (
          <p className={ERROR}>
            Inspect {notInspected.map((each) => each.name).join(' and ')} first. Until then, no
            version of it is known.
          </p>
        )}
        {wrong && <p className={ERROR}>{wrong}.</p>}
        <textarea
          aria-label="Query"
          aria-describedby="query-help"
          className="mt-3 block min-h-40 w-full rounded border border-gray-300 bg-white px-3 py-2 font-mono text-sm text-gray-900 placeholder:text-gray-500 dark:border-gray-600 dark:bg-gray-950 dark:text-gray-100 dark:placeholder:text-gray-400"
          placeholder={`SELECT * FROM ${chosen[0]?.name || 'orders'} LIMIT 10`}
          spellCheck={false}
          maxLength={20_000}
          value={sql}
          onChange={(event) => setSql(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) submit()
          }}
        />
        <div className="mt-3 flex flex-wrap items-center gap-3">
          {!asking && (
            <Button type="submit" disabled={!ready || run.isPending}>
              Run
            </Button>
          )}
          <p id="query-help" className={NOTE}>
            Ctrl+Enter runs it too.
          </p>
        </div>
      </form>
      {asking && (
        <LargeRead
          download={download}
          note="A query that needs few columns or partitions reads less."
          onDone={(go) => (go ? begin() : setAsking(false))}
        />
      )}
      {run.error ? (
        <p role="alert" className={ERROR}>
          Not run: {run.error.message}.
        </p>
      ) : (
        shown !== undefined && <ConsoleAnswer queryId={shown} />
      )}
      <Earlier queries={state.queries} onChoose={choose} />
    </>
  )
}

/** The SQL console. */
export default function Sql() {
  const { data: state, error } = useConsole()
  const { data: tables, error: noTables } = useTables()
  const problem = error ?? noTables
  return (
    <>
      <PageHeading title="SQL">SQL</PageHeading>
      {problem && !(state && tables) && (
        <p role="alert" className={`mt-3 ${NOTE}`}>
          This could not be loaded ({problem.message}).
        </p>
      )}
      {!problem && !(state && tables) && <p className={`mt-3 ${NOTE}`}>Loading…</p>}
      {state &&
        tables &&
        (state.enabled ? <Editor state={state} tables={tables} /> : <TurnedOff />)}
    </>
  )
}

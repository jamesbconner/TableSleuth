import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import type {
  LibraryTable,
  SpeedChoice,
  SpeedKind,
  SpeedRequest,
  SpeedTests,
  Task,
} from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { LargeRead } from '@/components/LargeRead'
import { SaveCsv } from '@/components/SaveCsv'
import { FoldedSpeedResult, SpeedResult } from '@/components/SpeedResult'
import { TwoVersions } from '@/components/TwoVersions'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { SqlInput } from '@/components/ui/SqlInput'
import { TextLink } from '@/components/ui/TextLink'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { useSpeedChoice, useSpeedTests } from '@/hooks/useSpeed'
import { isActive } from '@/hooks/useTasks'
import { downloadOf, isLarge } from '@/utils/download'
import { speedCsv } from '@/utils/tableCsv'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const LABEL = 'flex flex-col gap-1 text-xs text-gray-600 dark:text-gray-400'
/** Something that works for every table. */
const EXAMPLE = 'SELECT *\nFROM this_table\nLIMIT 1000'
const COMPARISONS = ['=', '<', '<=', '>', '>='] as const

type Comparison = (typeof COMPARISONS)[number]

/** What the user can change about a test. */
interface Inputs {
  kind: string
  column: string
  comparison: Comparison
  value: string
  sql: string
  runs: SpeedTests['runs'][number]
}

/** Only what this kind of test needs. */
function requestOf(inputs: Inputs, kind: SpeedKind): SpeedRequest {
  const { column, comparison, value, sql, runs } = inputs
  if (kind.has_sql) return { kind: kind.name, sql, runs }
  const request = { kind: kind.name, column, runs }
  return kind.has_condition ? { ...request, comparison, value } : request
}

interface FieldsProps {
  kind: SpeedKind
  columns: SpeedChoice['columns']
  inputs: Inputs
  change: (changed: Partial<Inputs>) => void
}

/** The column, and the condition if this kind of test has one. */
function ColumnFields({ kind, columns, inputs, change }: FieldsProps) {
  return (
    <>
      <label className={LABEL}>
        Column
        <Select
          className="max-w-72"
          value={inputs.column}
          onChange={(event) => change({ column: event.target.value })}
        >
          {columns.map((each) => (
            <option key={each.name} value={each.name}>
              {each.name} ({each.type})
            </option>
          ))}
        </Select>
      </label>
      {kind.has_condition && (
        <>
          <label className={LABEL}>
            Comparison
            <Select
              value={inputs.comparison}
              onChange={(event) => change({ comparison: event.target.value as Comparison })}
            >
              {COMPARISONS.map((each) => (
                <option key={each}>{each}</option>
              ))}
            </Select>
          </label>
          <label className={LABEL}>
            Value
            <Input
              className="w-48"
              maxLength={200}
              value={inputs.value}
              onChange={(event) => change({ value: event.target.value })}
            />
          </label>
        </>
      )}
    </>
  )
}

interface FormProps {
  table: LibraryTable
  choice: SpeedChoice
  tests: SpeedTests
  start: ReturnType<typeof useSpeedChoice>['start']
}

/** Chooses a query, and asks first when it can mean a large download. */
function QueryForm({ table, choice, tests, start }: FormProps) {
  const { before, after, columns } = choice
  const kinds = tests.kinds.filter((each) => tests.own_queries || !each.has_sql)
  const [inputs, setInputs] = useState<Inputs>({
    kind: kinds[0].name,
    column: columns[0].name,
    comparison: '=',
    value: '',
    sql: EXAMPLE,
    runs: tests.runs[0],
  })
  const change = (changed: Partial<Inputs>) => setInputs((now) => ({ ...now, ...changed }))
  const [asking, setAsking] = useState(false)
  const { button, close } = useReturnFocus()
  const kind = kinds.find((each) => each.name === inputs.kind) ?? kinds[0]
  const both = before.bytes === null || after.bytes === null ? null : before.bytes + after.bytes
  // The first read doesn't count, but is a download too.
  const reads = inputs.runs + 1
  const download = downloadOf(table, both === null ? null : both * reads)

  function begin() {
    setAsking(false)
    start.mutate(requestOf(inputs, kind))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (isLarge(download)) setAsking(true)
    else begin()
  }

  return (
    <>
      <form onSubmit={submit} onChange={() => setAsking(false)} className="mt-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className={LABEL}>
            Test
            <Select value={kind.name} onChange={(event) => change({ kind: event.target.value })}>
              {kinds.map((each) => (
                <option key={each.name} value={each.name}>
                  {each.label}
                </option>
              ))}
            </Select>
          </label>
          {kind.has_sql ? (
            <SqlInput
              aria-label="Query"
              className="min-h-28"
              required
              maxLength={2000}
              value={inputs.sql}
              onChange={(sql) => change({ sql })}
            />
          ) : (
            <ColumnFields kind={kind} columns={columns} inputs={inputs} change={change} />
          )}
          <label className={LABEL}>
            Runs
            <Select
              value={inputs.runs}
              onChange={(event) => change({ runs: Number(event.target.value) as Inputs['runs'] })}
            >
              {tests.runs.map((each) => (
                <option key={each}>{each}</option>
              ))}
            </Select>
          </label>
          {!asking && (
            <Button ref={button} type="submit" disabled={start.isPending}>
              Run the test
            </Button>
          )}
        </div>
        <p className={`mt-2 ${NOTE}`}>
          {kind.description} Each version is read {reads} times, and the first one doesn’t count.
          More runs can show a smaller difference.
        </p>
        {!tests.own_queries && (
          <p className={`mt-1 ${NOTE}`}>
            To test your own query, <TextLink to="/sql">turn on the SQL page</TextLink>.
          </p>
        )}
      </form>
      {asking && (
        <LargeRead
          download={download}
          note={`That is every file, ${reads} times.`}
          onDone={(go) => (go ? begin() : close(() => setAsking(false)))}
        />
      )}
      {start.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {start.error.message}.
        </p>
      )}
    </>
  )
}

interface NewTestProps {
  table: LibraryTable
  tests: SpeedTests
  before: string
  after: string
  task: Task | undefined
}

function NewTest({ table, tests, before, after, task }: NewTestProps) {
  const { choice, start } = useSpeedChoice(table.id, before, after)
  const { data, error } = choice
  if (error && !data) {
    return (
      <p role="alert" className={`mt-3 ${NOTE}`}>
        These can’t be tested: {error.message}.
      </p>
    )
  }
  if (!data) return <p className={`mt-3 ${NOTE}`}>Loading…</p>
  const gone = [data.before, data.after].some((each) => !each.in_table)
  return (
    <>
      <TwoVersions id={table.id} before={data.before} after={data.after} />
      {task && isActive(task) ? (
        <RunningTask task={task} label="Progress of the speed test" />
      ) : gone ? (
        <p className={`mt-3 ${NOTE}`}>The table no longer has both versions to test.</p>
      ) : data.columns.length === 0 ? (
        <p className={`mt-3 ${NOTE}`}>These versions have no column in common.</p>
      ) : (
        <QueryForm table={table} choice={data} tests={tests} start={start} />
      )}
      {task?.status === 'failed' && (
        <p className={ERROR}>The test failed: {task.progress_message}.</p>
      )}
    </>
  )
}

interface EarlierTestsProps {
  id: string
  title: string
  table: LibraryTable
  kinds: SpeedTests['kinds']
  tests: SpeedTests['tests']
  versionsAreKnown: boolean
}

/** Folded, because each test is long and the page can have 50 of them. */
function EarlierTests({ id, title, table, tests, ...more }: EarlierTestsProps) {
  if (tests.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby={id}>
      <h2 id={id} className={HEADING}>
        {title}
      </h2>
      <div className="card mt-3 divide-y overflow-hidden">
        {tests.map((test) => (
          <FoldedSpeedResult
            key={test.id}
            id={table.id}
            test={test}
            format={table.report.format}
            {...more}
          />
        ))}
      </div>
    </section>
  )
}

interface Props {
  table: LibraryTable
  /** The newest task that tested these two versions. */
  testing: (before: string, after: string) => Task | undefined
}

/** Measures which of two versions is faster to read. Both are in the address. */
export function Speed({ table, testing }: Props) {
  const [params] = useSearchParams()
  const [before, after] = [params.get('before') ?? '', params.get('after') ?? '']
  const { data: found, error } = useSpeedTests(table.id)
  if (error && !found) {
    return (
      <p role="alert" className={`mt-6 ${NOTE}`}>
        The speed tests could not be loaded ({error.message}).
      </p>
    )
  }
  if (!found) return <p className={`mt-6 ${NOTE}`}>Loading…</p>
  const isChosen = before !== '' && after !== ''
  const ofThese = found.tests.filter(
    (test) => test.before.snapshot_id === before && test.after.snapshot_id === after,
  )
  // They come with the newest first.
  const [newest, ...earlier] = ofThese
  const others = found.tests.filter((test) => !ofThese.includes(test))
  const history = <TextLink to={`/tables/${table.id}/history`}>in the history</TextLink>
  return (
    <>
      <section className="mt-6" aria-labelledby="speed">
        <h2 id="speed" className={HEADING}>
          Which version is faster to read
        </h2>
        <p className={`mt-1 ${NOTE}`}>
          Runs the same query on two versions with DuckDB, where TableSleuth runs. Spark or Athena
          can behave differently.{' '}
          {isChosen ? <>Choose others {history}.</> : <>Choose two versions {history}.</>}
        </p>
        {found.tests.length > 0 && (
          <SaveCsv
            name={`${table.name}-speed`}
            text={() => speedCsv(table.name, found.tests, found.kinds)}
            className="-ml-2"
          />
        )}
        {isChosen && (
          <NewTest
            key={`${before} ${after}`}
            table={table}
            tests={found}
            before={before}
            after={after}
            task={testing(before, after)}
          />
        )}
        {newest && (
          <div className="mt-4">
            <SpeedResult
              key={newest.id}
              test={newest}
              kinds={found.kinds}
              format={table.report.format}
            />
          </div>
        )}
      </section>
      <EarlierTests
        id="earlier"
        title="Earlier tests of these versions"
        table={table}
        kinds={found.kinds}
        tests={earlier}
        versionsAreKnown
      />
      <EarlierTests
        id="others"
        title={isChosen ? 'Tests of other versions' : 'Earlier tests'}
        table={table}
        kinds={found.kinds}
        tests={others}
        versionsAreKnown={false}
      />
    </>
  )
}

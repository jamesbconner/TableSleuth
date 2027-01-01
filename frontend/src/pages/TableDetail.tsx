import clsx from 'clsx'
import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router'
import type { Inspection, LibraryTable } from '@/api/types'
import { Compare } from '@/components/Compare'
import { Details } from '@/components/Details'
import { Files } from '@/components/Files'
import { Findings } from '@/components/Findings'
import { History } from '@/components/History'
import { InspectionStatus } from '@/components/InspectionStatus'
import { Maintenance } from '@/components/Maintenance'
import { ResultBadge } from '@/components/ResultBadge'
import { Profile } from '@/components/Profile'
import { Sample } from '@/components/Sample'
import { Schema } from '@/components/Schema'
import { Speed } from '@/components/Speed'
import { TableTabs } from '@/components/TableTabs'
import { UnusedFiles } from '@/components/UnusedFiles'
import { Version3 } from '@/components/Version3'
import { Button } from '@/components/ui/Button'
import { Fact } from '@/components/ui/Fact'
import { Input } from '@/components/ui/Input'
import { Notice } from '@/components/ui/Notice'
import { PageHeading } from '@/components/ui/PageHeading'
import { TextLink } from '@/components/ui/TextLink'
import { useInspect, useLastInspection, useTableTasks } from '@/hooks/useInspection'
import { useRemoveTable, useRenameTable, useTable } from '@/hooks/useLibrary'
import { useLostCatalogs } from '@/hooks/useLostCatalogs'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { isActive } from '@/hooks/useTasks'
import { formatBytes, formatCount } from '@/utils/format'
import { sourceAddress } from '@/utils/source'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const SECTIONS = [
  'findings',
  'history',
  'files',
  'schema',
  'sample',
  'profile',
  'speed',
  'unused',
  'version-3',
  'compare',
]
const FORMATS = { iceberg: 'Iceberg', delta: 'Delta' }

function pageTitle(name: string, section = 'overview'): string {
  const words = section === 'unused' ? 'unused files' : section.replace('-', ' ')
  return `${name}, ${words}`
}

function RenameForm({ table, onDone }: { table: LibraryTable; onDone: () => void }) {
  const [name, setName] = useState(table.name)
  const rename = useRenameTable(table.id)

  function submit(event: FormEvent) {
    event.preventDefault()
    rename.mutate(name, { onSuccess: onDone })
  }

  return (
    <form onSubmit={submit}>
      <div className="flex flex-wrap gap-2">
        <Input
          autoFocus
          aria-label="Name in the library"
          className="min-w-0 flex-1 basis-64"
          maxLength={200}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <Button type="submit" disabled={!name.trim() || rename.isPending}>
          Save name
        </Button>
        <Button variant="quiet" onClick={onDone}>
          Cancel
        </Button>
      </div>
      {rename.error && (
        <p role="alert" className={ERROR}>
          {rename.error.message}.
        </p>
      )}
    </form>
  )
}

function RemoveQuestion({ id, onDone }: { id: number; onDone: () => void }) {
  const remove = useRemoveTable(id)
  const navigate = useNavigate()
  return (
    <div className="card mt-4 flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
      <p className="flex-1 basis-64 text-gray-900 dark:text-gray-100">
        Remove this table from the library? The table itself stays as it is.
      </p>
      <Button
        autoFocus
        disabled={remove.isPending}
        onClick={() => remove.mutate(undefined, { onSuccess: () => navigate('/tables') })}
      >
        Remove
      </Button>
      <Button variant="quiet" onClick={onDone}>
        Keep it
      </Button>
      {remove.error && (
        <p role="alert" className={ERROR}>
          {remove.error.message}.
        </p>
      )}
    </div>
  )
}

function Report({ table }: { table: LibraryTable }) {
  const { report, source } = table
  const unreadable = report.result === 'unreadable'
  return (
    <dl className="card mt-4 divide-y">
      <Fact name="Format">
        {FORMATS[report.format]}
        {report.format_version && `, ${report.format === 'iceberg' ? 'version ' : ''}`}
        {report.format_version}
        {report.format === 'iceberg' && report.format_version && !unreadable && (
          <>
            {'. '}
            <TextLink to={`/tables/${table.id}/version-3`}>
              {report.format_version === '3'
                ? 'Which engines can read it'
                : 'What version 3 would change'}
            </TextLink>
          </>
        )}
      </Fact>
      <Fact name={source.kind === 'catalog' ? 'In the catalog' : 'Path'}>
        <span className={clsx(source.kind === 'path' && 'font-mono')}>{sourceAddress(source)}</span>
      </Fact>
      {source.kind === 'catalog' && report.location && (
        <Fact name="Location">
          <span className="font-mono">{report.location}</span>
        </Fact>
      )}
      {!unreadable && (
        <>
          <Fact name="Rows">{formatCount(report.rows)}</Fact>
          <Fact name="Data files">{formatCount(report.files)}</Fact>
          <Fact name="Size">{formatBytes(report.bytes)}</Fact>
          <Fact name="Last written by">{report.last_writer ?? 'Unknown'}</Fact>
        </>
      )}
      {report.format_version && (
        <Fact name="Features in use">{report.features.join(', ') || 'None'}</Fact>
      )}
    </dl>
  )
}

function Notices({ table }: { table: LibraryTable }) {
  const { report, check_error: checkError, recreated_at: recreatedAt } = table
  // The top of the page says it already.
  const isLost = useLostCatalogs([table]).tables.length > 0
  return (
    <>
      {checkError && !isLost && (
        <Notice>
          The table could not be opened: {checkError}. What you see here is from the last time that
          it could.
        </Notice>
      )}
      {report.problems.map((problem) => (
        <Notice key={problem}>{problem}.</Notice>
      ))}
      {recreatedAt && (
        <Notice>
          Another table has this place now. The first one was replaced before{' '}
          {new Date(recreatedAt).toLocaleString()}.
        </Notice>
      )}
    </>
  )
}

interface SectionProps {
  table: LibraryTable
  tasks: ReturnType<typeof useTableTasks>
  last: Inspection | null | undefined
  inspecting: boolean
}

/** The part of the page that the address names. */
function Section({ table, tasks, last, inspecting }: SectionProps) {
  const { section } = useParams()
  const { source } = table
  switch (section) {
    case 'findings':
      return <Findings table={table} inspecting={inspecting} />
    case 'history':
      return <History table={table} older={tasks.older} inspecting={inspecting} />
    case 'files':
      return <Files table={table} listing={tasks.listing} inspecting={inspecting} />
    case 'schema':
      return <Schema table={table} inspecting={inspecting} />
    case 'sample':
      return <Sample table={table} sampling={tasks.sampling} inspecting={inspecting} />
    case 'profile':
      return <Profile table={table} profiling={tasks.profiling} inspecting={inspecting} />
    case 'speed':
      return <Speed table={table} testing={tasks.testing} />
    case 'unused':
      return <UnusedFiles table={table} task={tasks.unused} />
    case 'version-3':
      return <Version3 id={table.id} />
    case 'compare':
      return <Compare table={table} listing={tasks.listing} />
  }
  return (
    <>
      <Notices table={table} />
      <Report table={table} />
      <Details id={table.id} inspected={!!last && table.report.result !== 'unreadable'} />
      {source.kind === 'catalog' && <Maintenance id={table.id} catalog={source.catalog} />}
    </>
  )
}

function Detail({ table }: { table: LibraryTable }) {
  const [open, setOpen] = useState<'rename' | 'remove' | null>(null)
  const tasks = useTableTasks(table.id)
  const { data: last } = useLastInspection(table.id)
  const inspect = useInspect(table.id)
  const inspecting = inspect.isPending || (!!tasks.inspection && isActive(tasks.inspection))
  const { section } = useParams()
  const { catalogs: lost } = useLostCatalogs([table])
  const { button: renameButton, close: closeRename } = useReturnFocus()
  const { button: removeButton, close: closeRemove } = useReturnFocus()

  return (
    <>
      {open === 'rename' ? (
        <RenameForm table={table} onDone={() => closeRename(() => setOpen(null))} />
      ) : (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <PageHeading title={pageTitle(table.name, section)} className="min-w-0 break-words">
            {table.name}
          </PageHeading>
          <ResultBadge table={table} />
          <div className="ml-auto flex items-center gap-1">
            <Button ref={renameButton} variant="quiet" onClick={() => setOpen('rename')}>
              Rename
            </Button>
            <Button ref={removeButton} variant="quiet" onClick={() => setOpen('remove')}>
              Remove
            </Button>
            <Button disabled={inspecting} onClick={() => inspect.mutate()}>
              {inspecting ? 'Inspecting…' : 'Inspect'}
            </Button>
          </div>
        </div>
      )}
      <p className={`mt-1 ${NOTE}`}>
        {last && `Last inspected ${new Date(last.finished_at).toLocaleString()}`}
        {last === null && 'Not inspected yet'}
      </p>
      {inspect.error && (
        <p role="alert" className={ERROR}>
          The inspection could not be started: {inspect.error.message}.
        </p>
      )}
      {open === 'remove' && (
        <RemoveQuestion id={table.id} onDone={() => closeRemove(() => setOpen(null))} />
      )}
      {lost.length > 0 && (
        <Notice>
          The catalog {lost[0]} is no longer configured, so this table can’t be read again until
          .pyiceberg.yaml uses this name. What earlier inspections found is still here, and would be
          lost if you remove the table.
        </Notice>
      )}
      <InspectionStatus table={table} task={tasks.inspection} last={last} />
      <TableTabs id={table.id} />
      <Section table={table} tasks={tasks} last={last} inspecting={inspecting} />
    </>
  )
}

export default function TableDetail() {
  const { id: idInAddress, section } = useParams()
  const id = Number(idInAddress)
  const { data: table, error } = useTable(id)
  if (section && !SECTIONS.includes(section)) {
    return <Navigate to={`/tables/${id}`} replace />
  }

  return (
    <>
      <p className="mb-3 text-sm">
        <TextLink to="/tables">All tables</TextLink>
      </p>
      {error && !table && (
        <p role="alert" className={NOTE}>
          The table could not be loaded ({error.message}).
        </p>
      )}
      {!error && !table && <p className={NOTE}>Loading…</p>}
      {table && <Detail key={table.id} table={table} />}
    </>
  )
}

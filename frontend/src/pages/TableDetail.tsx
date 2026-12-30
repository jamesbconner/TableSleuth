import clsx from 'clsx'
import { useState, type FormEvent, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router'
import type { LibraryTable } from '@/api/types'
import { ResultBadge } from '@/components/ResultBadge'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useCheckTable, useRemoveTable, useRenameTable, useTable } from '@/hooks/useLibrary'
import { formatBytes, formatCount } from '@/utils/format'
import { sourceAddress } from '@/utils/source'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const FORMATS = { iceberg: 'Iceberg', delta: 'Delta' }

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

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="px-4 py-3 text-sm sm:flex sm:gap-4">
      <dt className="shrink-0 text-gray-600 sm:w-40 dark:text-gray-400">{name}</dt>
      <dd className="min-w-0 break-words text-gray-900 tabular-nums dark:text-gray-100">
        {children}
      </dd>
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
  const notices = [
    ...(checkError
      ? [`The latest check failed: ${checkError}. What you see here is from the one before.`]
      : []),
    ...report.problems.map((problem) => `${problem}.`),
    ...(recreatedAt
      ? [
          `Another table has this place now. The first one was replaced before ${new Date(recreatedAt).toLocaleString()}.`,
        ]
      : []),
  ]
  if (notices.length === 0) return null
  return (
    <ul className="mt-4 space-y-2" aria-label="Notices">
      {notices.map((notice) => (
        <li
          key={notice}
          className="rounded bg-[var(--color-ember-50)] px-4 py-2 text-sm text-[var(--color-ember-900)] dark:bg-[var(--color-ember-950)] dark:text-[var(--color-ember-100)]"
        >
          {notice}
        </li>
      ))}
    </ul>
  )
}

function Detail({ table }: { table: LibraryTable }) {
  const [open, setOpen] = useState<'rename' | 'remove' | null>(null)
  const check = useCheckTable(table.id)
  const close = () => setOpen(null)

  return (
    <>
      {open === 'rename' ? (
        <RenameForm table={table} onDone={close} />
      ) : (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h1 className="min-w-0 text-xl font-semibold break-words text-gray-900 dark:text-gray-100">
            {table.name}
          </h1>
          <ResultBadge table={table} />
          <div className="ml-auto flex items-center gap-1">
            <Button variant="quiet" onClick={() => setOpen('rename')}>
              Rename
            </Button>
            <Button variant="quiet" onClick={() => setOpen('remove')}>
              Remove
            </Button>
            <Button disabled={check.isPending} onClick={() => check.mutate(undefined)}>
              {check.isPending ? 'Checking…' : 'Check again'}
            </Button>
          </div>
        </div>
      )}
      <p className={`mt-1 ${NOTE}`}>Checked {new Date(table.reported_at).toLocaleString()}</p>
      {check.error && (
        <p role="alert" className={ERROR}>
          The check could not run ({check.error.message}).
        </p>
      )}
      {open === 'remove' && <RemoveQuestion id={table.id} onDone={close} />}
      <Notices table={table} />
      <Report table={table} />
    </>
  )
}

export default function TableDetail() {
  const id = Number(useParams().id)
  const { data: table, error } = useTable(id)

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

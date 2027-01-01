import type { LibraryTable, Task, UnusedFiles as Result } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { Button } from '@/components/ui/Button'
import { Command } from '@/components/ui/Command'
import { Notice } from '@/components/ui/Notice'
import { TextLink } from '@/components/ui/TextLink'
import { useCatalogs } from '@/hooks/useConnections'
import { isActive } from '@/hooks/useTasks'
import { useUnusedFiles } from '@/hooks/useUnusedFiles'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const CELL = 'px-4 py-2.5'

type Format = LibraryTable['report']['format']

function files(count: number): string {
  return `${formatCount(count)} ${count === 1 ? 'file' : 'files'}`
}

function FileTable({ result }: { result: Result }) {
  return (
    <>
      <h3 className={`mt-6 ${HEADING}`}>
        {result.files > result.largest.length
          ? `The largest ${formatCount(result.largest.length)}`
          : 'The files'}
      </h3>
      <table className="card mt-2 w-full text-sm text-gray-700 dark:text-gray-300">
        <thead className="border-b text-xs text-gray-600 dark:text-gray-400">
          <tr>
            <th className={`${CELL} text-left font-medium`}>In the table’s folder</th>
            <th className={`${CELL} hidden text-left font-medium sm:table-cell`}>Written</th>
            <th className={`${CELL} text-right font-medium`}>Size</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {result.largest.map((file) => (
            <tr key={file.path}>
              <th
                scope="row"
                className={`${CELL} text-left font-mono text-xs font-normal break-all`}
              >
                {file.path}
              </th>
              <td className={`${CELL} hidden whitespace-nowrap sm:table-cell`}>
                {new Date(file.written_at).toLocaleString()}
              </td>
              <td className={`${CELL} text-right whitespace-nowrap tabular-nums`}>
                {formatBytes(file.bytes)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

function HowSparkDoes({ format, command }: { format: Format; command: string | null }) {
  const isDelta = format === 'delta'
  const note = `mt-2 max-w-prose ${NOTE}`
  return (
    <>
      {command ? (
        <>
          <p className={note}>
            This command makes Spark look for itself, and only lists what it finds. Without{' '}
            <code className="font-mono">{isDelta ? ' DRY RUN' : ', dry_run => true'}</code> it
            deletes the files.
          </p>
          <Command text={command} />
        </>
      ) : (
        <p className={note}>
          Spark does it with{' '}
          <code className="font-mono">{isDelta ? 'VACUUM' : 'remove_orphan_files'}</code>. Try it
          with <code className="font-mono">{isDelta ? 'DRY RUN' : 'dry_run => true'}</code> first,
          which only lists them.
        </p>
      )}
      {isDelta && (
        <p className={note}>
          VACUUM also deletes files that only older versions need. You can’t go back to those
          versions afterwards.
        </p>
      )}
    </>
  )
}

function HowToDelete({ format, command }: { format: Format; command: string | null }) {
  return (
    <section className="mt-6">
      <h3 className={HEADING}>Before you delete them</h3>
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        A deleted file can’t be brought back. TableSleuth only sees what this table uses, not
        whether something else reads the files, such as a copy of the table in another place. It
        never deletes anything itself.
      </p>
      <HowSparkDoes format={format} command={command} />
    </section>
  )
}

function Found({ format, result }: { format: Format; result: Result }) {
  const { files: count, bytes, listed, recent, elsewhere } = result
  return (
    <>
      <p className="mt-4 text-sm text-gray-900 dark:text-gray-100">
        {count === 0
          ? 'Every file that is old enough to judge is in use.'
          : `Nothing uses ${files(count)}, ${formatBytes(bytes)} in all.`}
      </p>
      <p className={`mt-1 ${NOTE}`}>
        Looked at {files(listed)} on {new Date(result.checked_at).toLocaleString()}.
        {recent > 0 &&
          ` ${files(recent)} less than ${formatCount(result.wait_days)} days old may be from a write that is still going on.`}
        {elsewhere > 0 &&
          ` The table also uses ${files(elsewhere)} outside its folder. Unused files there were not looked for.`}
      </p>
      {count > 0 && (
        <>
          <FileTable result={result} />
          <HowToDelete format={format} command={result.command} />
        </>
      )}
    </>
  )
}

function Search({ table, task }: Props) {
  const { found, start } = useUnusedFiles(table.id)
  const running = !!task && isActive(task)
  // An earlier list may be what this one refused to say, so it isn't shown with the reason.
  const refused = task?.status === 'failed'
  const isDelta = table.report.format === 'delta'

  return (
    <>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className={`flex-1 basis-80 ${NOTE}`}>
          Compares every file in the table’s folder with those that its versions use. Writes that
          failed leave such files{!isDelta && ', and so do some ways to remove old versions'}.
          {isDelta && (
            <>
              {' '}
              Files that only older versions need are not listed here. When there are many, the{' '}
              <TextLink to={`/tables/${table.id}/findings`}>findings</TextLink> say so.
            </>
          )}
        </p>
        <Button disabled={running || start.isPending} onClick={() => start.mutate()}>
          {found.data || refused ? 'Look again' : 'Look for unused files'}
        </Button>
      </div>
      {start.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {start.error.message}.
        </p>
      )}
      {running && <RunningTask task={task} label="Progress of the search" />}
      {refused && (
        <Notice>There is no list of unused files, because of this: {task.progress_message}.</Notice>
      )}
      {found.error && (
        <p role="alert" className={ERROR}>
          The last result could not be loaded ({found.error.message}).
        </p>
      )}
      {!refused && found.data && <Found format={table.report.format} result={found.data} />}
    </>
  )
}

interface Props {
  table: LibraryTable
  /** The newest search. */
  task: Task | undefined
}

function Content({ table, task }: Props) {
  const { source } = table
  const { data: catalogs, isPending } = useCatalogs()
  const inS3Tables =
    source.kind === 'catalog' &&
    catalogs?.find(({ name }) => name === source.catalog)?.kind === 's3tables'
  // Not offered before it is known whether this can work.
  if (source.kind === 'catalog' && isPending) return <p className={`mt-1 ${NOTE}`}>Loading…</p>
  if (inS3Tables) {
    return (
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        Not available. S3 Tables doesn’t show single files, so TableSleuth can’t look for them. AWS
        cleans them up itself. See its state in the{' '}
        <TextLink to={`/tables/${table.id}`}>overview</TextLink>.
      </p>
    )
  }
  return <Search table={table} task={task} />
}

/** Files in the table's folder that nothing uses. */
export function UnusedFiles(props: Props) {
  return (
    <section className="mt-6" aria-labelledby="unused">
      <h2 id="unused" className={HEADING}>
        Unused files
      </h2>
      <Content {...props} />
    </section>
  )
}

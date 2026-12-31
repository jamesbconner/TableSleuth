import type { Dashboard as DashboardData, Task } from '@/api/types'
import { LevelBadge } from '@/components/LevelBadge'
import { TaskCard } from '@/components/TaskCard'
import { ButtonLink } from '@/components/ui/Button'
import { TextLink } from '@/components/ui/TextLink'
import { useDashboard } from '@/hooks/useDashboard'
import { isActive, useLiveTasks, useTasks } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'
import { PageHeading } from '@/components/ui/PageHeading'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

function TableName({ id, name }: { id: number; name: string }) {
  return (
    <TextLink to={`/tables/${id}/findings`} className="min-w-0 break-words">
      {name}
    </TextLink>
  )
}

function OpenFindings({ data }: { data: DashboardData }) {
  const { findings, levels } = data
  const total = levels.high + levels.medium + levels.low
  const counts = (['high', 'medium', 'low'] as const)
    .filter((level) => levels[level] > 0)
    .map((level) => `${formatCount(levels[level])} ${level}`)
  return (
    <section className="mt-6" aria-labelledby="open">
      <h2 id="open" className={HEADING}>
        Open findings
      </h2>
      <p className={`mt-1 ${NOTE}`}>
        {total === 0 ? 'None in the tables that were checked.' : `${counts.join(', ')}.`}
        {total > findings.length && ` Showing the worst ${findings.length}.`}
      </p>
      {findings.length > 0 && (
        <ul className="card mt-3 divide-y">
          {findings.map((each) => (
            <li
              key={`${each.table_id} ${each.rule} ${each.subject}`}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm"
            >
              <span className="w-16 shrink-0">
                <LevelBadge level={each.level} />
              </span>
              <span className="text-gray-900 sm:w-64 dark:text-gray-100">{each.title}</span>
              <TableName id={each.table_id} name={each.table_name} />
              <time
                dateTime={each.first_seen_at}
                className="text-xs text-gray-600 sm:ml-auto dark:text-gray-400"
              >
                Since {new Date(each.first_seen_at).toLocaleDateString()}
              </time>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function NotChecked({ tables }: { tables: DashboardData['not_checked'] }) {
  if (tables.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="unchecked">
      <h2 id="unchecked" className={HEADING}>
        Not checked
      </h2>
      <p className={`mt-1 ${NOTE}`}>These can have problems that are not shown above.</p>
      <ul className="card mt-3 divide-y">
        {tables.map((each) => (
          <li key={each.table_id} className="px-4 py-2.5 text-sm">
            <TableName id={each.table_id} name={each.table_name} />
            <p className={`break-words ${NOTE}`}>{each.reason}.</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function describe({ kind, title, versions }: DashboardData['changes'][number]): string {
  if (kind === 'found') return `Found: ${title}`
  if (kind === 'resolved') return `Resolved: ${title}`
  return `${formatCount(versions)} new ${versions === 1 ? 'version' : 'versions'}`
}

function Changes({ changes }: { changes: DashboardData['changes'] }) {
  if (changes.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="changes">
      <h2 id="changes" className={HEADING}>
        What inspections noticed lately
      </h2>
      <ul className="card mt-3 divide-y">
        {changes.map((each, index) => (
          <li
            // Two findings of a table can have the same time, title and all.
            key={index}
            className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm"
          >
            <span className="text-gray-900 sm:w-84 dark:text-gray-100">{describe(each)}</span>
            <TableName id={each.table_id} name={each.table_name} />
            <time
              dateTime={each.at}
              className="text-xs text-gray-600 tabular-nums sm:ml-auto dark:text-gray-400"
            >
              {new Date(each.at).toLocaleString()}
            </time>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Running({ tasks, live }: { tasks: Task[]; live: boolean }) {
  if (tasks.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="running">
      <h2 id="running" className={HEADING}>
        Running now
      </h2>
      <ul className="mt-3 space-y-3">
        {tasks.map((task) => (
          <TaskCard key={task.id} task={task} live={live} />
        ))}
      </ul>
    </section>
  )
}

function Header({ tables }: { tables: number | undefined }) {
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Dashboard">Dashboard</PageHeading>
        {tables === 0 && <ButtonLink to="/tables/add">Add a table</ButtonLink>}
        {!!tables && (
          <TextLink to="/limits" className="text-sm">
            Change the limits
          </TextLink>
        )}
      </div>
      {tables === 0 && (
        <p className={`mt-1 ${NOTE}`}>
          No tables yet. Each one that you add is inspected, and its problems are shown here.
        </p>
      )}
    </>
  )
}

export default function Dashboard() {
  const { live } = useLiveTasks()
  const { data: tasks } = useTasks(live)
  const { data, error } = useDashboard(tasks)

  return (
    <>
      <Header tables={data?.tables} />
      {error && (
        <p role="alert" className={`mt-1 ${NOTE}`}>
          The dashboard could not be loaded ({error.message}).
          {data && ' What is shown can be out of date.'}
        </p>
      )}
      {!error && !data && <p className={`mt-1 ${NOTE}`}>Loading…</p>}
      <Running tasks={tasks?.filter(isActive) ?? []} live={live} />
      {data && data.tables > 0 && (
        <>
          <OpenFindings data={data} />
          <NotChecked tables={data.not_checked} />
          <Changes changes={data.changes} />
        </>
      )}
    </>
  )
}

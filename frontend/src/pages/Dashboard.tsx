import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Dashboard as DashboardData, Task } from '@/api/types'
import { Changes } from '@/components/Changes'
import { ConnectionSummary } from '@/components/ConnectionSummary'
import { TaskCard } from '@/components/TaskCard'
import { ButtonLink } from '@/components/ui/Button'
import { TextLink } from '@/components/ui/TextLink'
import { useDashboard } from '@/hooks/useDashboard'
import { isActive, useLiveTasks, useTasks } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'
import { formatLevels } from '@/utils/levels'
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

const NUMBER = 'card block h-full px-4 py-3'

interface NumberCardProps {
  label: string
  value: string
  note?: string
  /** The list behind the number: a page, or a part of this one. */
  to?: string
}

function NumberCard({ label, value, note, to }: NumberCardProps) {
  const content: ReactNode = (
    <>
      <span className={`block ${NOTE}`}>{label}</span>
      <span className="block text-xl font-semibold text-gray-900 tabular-nums dark:text-gray-100">
        {value}
      </span>
      {note && <span className="block text-xs text-gray-600 dark:text-gray-400">{note}</span>}
    </>
  )
  const className = `${NUMBER} hover:bg-gray-50 dark:hover:bg-gray-800`
  if (!to) {
    return (
      <li>
        <div className={NUMBER}>{content}</div>
      </li>
    )
  }
  return (
    <li>
      {to.startsWith('#') ? (
        // Only the browser's own link scrolls there.
        <a href={to} className={className}>
          {content}
        </a>
      ) : (
        <Link to={to} className={className}>
          {content}
        </Link>
      )}
    </li>
  )
}

function describeRecent({ found, resolved, new_versions: versions }: DashboardData['recent']) {
  return [
    found > 0 && `${formatCount(found)} new ${found === 1 ? 'finding' : 'findings'}`,
    resolved > 0 && `${formatCount(resolved)} resolved ${resolved === 1 ? 'finding' : 'findings'}`,
    versions > 0 &&
      `${formatCount(versions)} ${versions === 1 ? 'inspection' : 'inspections'} with new versions`,
  ]
    .filter(Boolean)
    .join(', ')
}

function Numbers({ data }: { data: DashboardData }) {
  const { tables, levels, recent, not_checked: unchecked } = data
  const open = levels.high + levels.medium + levels.low
  const changes = recent.found + recent.resolved + recent.new_versions
  return (
    <ul aria-label="All tables" className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <NumberCard label="Tables" value={formatCount(tables)} to="/tables" />
      <NumberCard
        label="Open findings"
        value={formatCount(open)}
        note={formatLevels(levels)}
        to="/findings"
      />
      <NumberCard
        label="Table changes in past 7 days"
        value={formatCount(changes)}
        note={describeRecent(recent)}
        to={changes > 0 ? '#changes' : undefined}
      />
      <NumberCard
        label="Tables not checked"
        value={formatCount(unchecked.length)}
        to={unchecked.length > 0 ? '#unchecked' : undefined}
      />
    </ul>
  )
}

function NotChecked({ tables }: { tables: DashboardData['not_checked'] }) {
  if (tables.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="unchecked">
      <h2 id="unchecked" className={`scroll-mt-20 ${HEADING}`}>
        Not checked
      </h2>
      <p className={`mt-1 ${NOTE}`}>These can have problems that TableSleuth doesn’t know of.</p>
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
      {data && data.tables > 0 && <Numbers data={data} />}
      <ConnectionSummary />
      <Running tasks={tasks?.filter(isActive) ?? []} live={live} />
      {data && data.tables > 0 && (
        <>
          <Changes />
          <NotChecked tables={data.not_checked} />
        </>
      )}
    </>
  )
}

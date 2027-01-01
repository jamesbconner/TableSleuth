import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Dashboard as DashboardData, Task } from '@/api/types'
import { LevelBadge } from '@/components/LevelBadge'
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
    found > 0 && `${formatCount(found)} found`,
    resolved > 0 && `${formatCount(resolved)} resolved`,
    versions > 0 && `${formatCount(versions)} with new versions`,
  ]
    .filter(Boolean)
    .join(', ')
}

function Numbers({ data }: { data: DashboardData }) {
  const { tables, levels, recent, not_checked: unchecked } = data
  const open = levels.high + levels.medium + levels.low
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
        label="Tables not checked"
        value={formatCount(unchecked.length)}
        to={unchecked.length > 0 ? '#unchecked' : undefined}
      />
      <NumberCard
        label="Noticed in the last 7 days"
        value={formatCount(recent.found + recent.resolved + recent.new_versions)}
        note={describeRecent(recent)}
        to={data.changes.length > 0 ? '#changes' : undefined}
      />
    </ul>
  )
}

function OpenFindings({ data }: { data: DashboardData }) {
  const { findings, levels } = data
  const total = levels.high + levels.medium + levels.low
  return (
    <section className="mt-6" aria-labelledby="open">
      <h2 id="open" className={HEADING}>
        Open findings
      </h2>
      {total === 0 && <p className={`mt-1 ${NOTE}`}>None in the tables that were checked.</p>}
      {total > findings.length && (
        <p className={`mt-1 ${NOTE}`}>Showing the worst {findings.length}.</p>
      )}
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
      <h2 id="unchecked" className={`scroll-mt-20 ${HEADING}`}>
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

function Changes({ data: { changes, recent: counts } }: { data: DashboardData }) {
  const recent = counts.found + counts.resolved + counts.new_versions
  if (changes.length === 0) return null
  return (
    <section className="mt-6" aria-labelledby="changes">
      <h2 id="changes" className={`scroll-mt-20 ${HEADING}`}>
        What inspections noticed lately
      </h2>
      {recent > changes.length && (
        <p className={`mt-1 ${NOTE}`}>Showing the newest {changes.length}.</p>
      )}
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
      {data && data.tables > 0 && <Numbers data={data} />}
      <Running tasks={tasks?.filter(isActive) ?? []} live={live} />
      {data && data.tables > 0 && (
        <>
          <OpenFindings data={data} />
          <NotChecked tables={data.not_checked} />
          <Changes data={data} />
        </>
      )}
    </>
  )
}

import { useState } from 'react'
import type { Dashboard } from '@/api/types'
import { FindingContent, FindingHeading } from '@/components/FindingContent'
import { LevelCounts } from '@/components/LevelBadge'
import { ButtonLink } from '@/components/ui/Button'
import { Foldout } from '@/components/ui/Foldout'
import { PageHeading } from '@/components/ui/PageHeading'
import { TextLink } from '@/components/ui/TextLink'
import { useDashboard } from '@/hooks/useDashboard'
import { useFindings } from '@/hooks/useFindings'
import { useLiveTasks, useTasks } from '@/hooks/useTasks'
import { formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'

function OpenFindings({ id }: { id: number }) {
  const { data, error } = useFindings(id)
  if (error && !data) {
    return (
      <p role="alert" className={NOTE}>
        The findings could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data) return <p className={NOTE}>Loading…</p>
  return (
    <ul className="divide-y border-t">
      {data.findings
        .filter(({ state }) => state === 'open')
        .map((each) => (
          <li key={each.id} className="py-3">
            <article aria-labelledby={`finding-${each.id}`}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <FindingHeading finding={each} />
              </div>
              <FindingContent finding={each} />
            </article>
          </li>
        ))}
    </ul>
  )
}

function TableRow({ table }: { table: Dashboard['by_table'][number] }) {
  const { table_id: id, table_name: name } = table
  // Only then its findings are loaded.
  const [opened, setOpened] = useState(false)
  return (
    <li>
      <Foldout
        summary={
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 className="min-w-0 text-sm font-medium break-words text-gray-900 dark:text-gray-100">
              {name}
            </h2>
            <LevelCounts levels={table} />
          </div>
        }
        action={
          <TextLink to={`/tables/${id}/findings`} aria-label={`Open the table ${name}`}>
            Open table
          </TextLink>
        }
        onOpen={() => setOpened(true)}
      >
        {opened && <OpenFindings id={id} />}
      </Foldout>
    </li>
  )
}

function describe({ by_table: tables, levels }: Dashboard): string {
  const total = levels.high + levels.medium + levels.low
  if (total === 0) return 'None in the tables that were checked.'
  const findings = `${formatCount(total)} open ${total === 1 ? 'finding' : 'findings'}`
  return `${findings} in ${formatCount(tables.length)} ${tables.length === 1 ? 'table' : 'tables'}, the worst first.`
}

function NotChecked({ count }: { count: number }) {
  if (count === 0) return null
  return (
    <p className={`mt-3 ${NOTE}`}>
      {formatCount(count)} {count === 1 ? 'table was' : 'tables were'} not checked, and can have
      problems that are not shown here. The <TextLink to="/">dashboard</TextLink> says why.
    </p>
  )
}

/** The open findings of all tables, by table. */
export default function Findings() {
  const { live } = useLiveTasks()
  const { data: tasks } = useTasks(live)
  const { data, error } = useDashboard(tasks)
  return (
    <>
      <div className="flex items-center justify-between gap-4">
        <PageHeading title="Findings">Findings</PageHeading>
        {data?.tables === 0 && <ButtonLink to="/tables/add">Add a table</ButtonLink>}
      </div>
      {error && (
        <p role="alert" className={`mt-1 ${NOTE}`}>
          The findings could not be loaded ({error.message}).
          {data && ' What is shown can be out of date.'}
        </p>
      )}
      {!error && !data && <p className={`mt-1 ${NOTE}`}>Loading…</p>}
      {data && (
        <p className={`mt-1 ${NOTE}`}>
          {data.tables === 0 ? (
            'No tables yet.'
          ) : (
            <>
              {describe(data)} <TextLink to="/settings">Change the limits</TextLink>
            </>
          )}
        </p>
      )}
      {data && data.by_table.length > 0 && (
        <ul className="card mt-4 divide-y overflow-hidden">
          {data.by_table.map((each) => (
            <TableRow key={each.table_id} table={each} />
          ))}
        </ul>
      )}
      {data && <NotChecked count={data.not_checked.length} />}
    </>
  )
}

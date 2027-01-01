import { useSearchParams } from 'react-router'
import type { RecentChanges } from '@/api/types'
import { SearchBox } from '@/components/ui/SearchBox'
import { Select } from '@/components/ui/Select'
import { TextLink } from '@/components/ui/TextLink'
import { useChanges } from '@/hooks/useDashboard'
import { useLocalStorageState } from '@/hooks/useLocalStorage'
import { formatCount } from '@/utils/format'

const NOTE = 'mt-3 text-sm text-gray-600 dark:text-gray-400'
const AMOUNTS = [10, 25, 50, 100]

type Change = RecentChanges['changes'][number]

function describe({ kind, title, versions }: Change): string {
  if (kind === 'found') return `Found: ${title}`
  if (kind === 'resolved') return `Resolved: ${title}`
  return `${formatCount(versions)} new ${versions === 1 ? 'version' : 'versions'}`
}

function summarize({ total, changes }: RecentChanges, search: string): string {
  if (total === 0) return search ? 'No table with this name has changes.' : 'None.'
  if (total > changes.length) {
    return `Showing the newest ${formatCount(changes.length)} of ${formatCount(total)}.`
  }
  return `${formatCount(total)} ${total === 1 ? 'change' : 'changes'}.`
}

function ChangeRow({ change }: { change: Change }) {
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
      <span className="text-gray-900 sm:w-84 dark:text-gray-100">{describe(change)}</span>
      <TextLink to={`/tables/${change.table_id}/findings`} className="min-w-0 break-words">
        {change.table_name}
      </TextLink>
      <time
        dateTime={change.at}
        className="text-xs text-gray-600 tabular-nums sm:ml-auto dark:text-gray-400"
      >
        {new Date(change.at).toLocaleString()}
      </time>
    </li>
  )
}

/** What inspections noticed lately, in all tables or in those with a text in their name. */
export function Changes() {
  const [params, setParams] = useSearchParams()
  const search = params.get('q') ?? ''
  const [saved, save] = useLocalStorageState('dashboard.changes', AMOUNTS[0])
  const amount = AMOUNTS.includes(saved) ? saved : AMOUNTS[0]
  const { data, error } = useChanges(amount, search)

  function searchFor(text: string) {
    setParams(
      (now) => {
        if (text) now.set('q', text)
        else now.delete('q')
        return now
      },
      { replace: true },
    )
  }

  return (
    <section className="mt-6" aria-labelledby="changes">
      <h2
        id="changes"
        className="scroll-mt-20 text-sm font-medium text-gray-900 dark:text-gray-100"
      >
        Table changes in past 7 days
      </h2>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <SearchBox
          label="Filter changes by table"
          placeholder="Filter by table"
          className="w-full sm:w-80"
          value={search}
          onChange={searchFor}
        />
        <label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400">
          Show
          <Select value={amount} onChange={(event) => save(Number(event.target.value))}>
            {AMOUNTS.map((each) => (
              <option key={each}>{each}</option>
            ))}
          </Select>
        </label>
      </div>
      {error && (
        <p role="alert" className={NOTE}>
          The changes could not be loaded ({error.message}).
        </p>
      )}
      <p role="status" className={NOTE}>
        {data ? summarize(data, search) : !error && 'Loading…'}
      </p>
      {data && data.changes.length > 0 && (
        <ul className="card mt-2 divide-y" aria-labelledby="changes">
          {data.changes.map((each, index) => (
            // Two findings of a table can have the same time, title and all.
            <ChangeRow key={index} change={each} />
          ))}
        </ul>
      )}
    </section>
  )
}

import type { UseQueryResult } from '@tanstack/react-query'
import type { AwsStatus, LocalStatus } from '@/api/types'
import { Dot } from '@/components/ui/Dot'
import { TextLink } from '@/components/ui/TextLink'
import { useConnections } from '@/hooks/useConnections'
import { placesOf, type Check } from '@/utils/places'

/** What is known stays while it is checked again. */
function checkOf({ data, error }: UseQueryResult<AwsStatus | LocalStatus>): Check {
  if (error) return { state: 'failed', error: error.message }
  if (!data) return { state: 'checking' }
  if (data.state === 'not_set_up') return { state: 'off' }
  return { state: data.state, error: data.error ?? undefined }
}

/** Where tables can be read from, in one line. The Status page has the rest. */
export function ConnectionSummary() {
  const { aws, local, catalogs, namespaces } = useConnections()
  const places = placesOf(
    checkOf(aws),
    checkOf(local),
    (catalogs.data ?? []).map((catalog, index) => {
      const { isError, isSuccess, error } = namespaces[index]
      const state = isError ? 'failed' : isSuccess ? 'ok' : 'checking'
      return { ...catalog, state, error: error?.message }
    }),
  )
  if (catalogs.error) {
    places.push({ name: 'Catalogs', state: 'failed', text: catalogs.error.message })
  }
  const isWaiting = [aws, local, catalogs].some((query) => query.isPending)

  return (
    <section
      aria-labelledby="connections"
      className="card mt-3 flex flex-wrap items-baseline gap-x-6 gap-y-1 px-4 py-3 text-sm text-gray-600 dark:text-gray-400"
    >
      <h2 id="connections">Connections</h2>
      {places.length > 0 && (
        <ul className="contents">
          {places.map(({ name, state, text }) => (
            <li key={name} className="flex min-w-0 items-baseline gap-2">
              <Dot state={state} />
              <span className="min-w-0 break-words">
                <span className="font-medium text-gray-900 dark:text-gray-100">{name}</span>{' '}
                <span
                  className={
                    state === 'failed'
                      ? 'text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
                      : undefined
                  }
                >
                  {text}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {isWaiting && <p>Checking…</p>}
      {!isWaiting && places.length === 0 && <p>None set up yet</p>}
      <TextLink to="/status" className="sm:ml-auto" aria-label="Details of the connections">
        Details
      </TextLink>
    </section>
  )
}

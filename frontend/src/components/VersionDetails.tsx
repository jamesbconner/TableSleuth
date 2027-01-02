import type { ReactNode } from 'react'
import { useVersion } from '@/hooks/useInspection'
import { deletedText } from '@/utils/compare'
import { readRecorded } from '@/utils/recorded'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const LIST = 'mt-2 grid gap-x-8 gap-y-2 sm:grid-cols-2 lg:grid-cols-3'

function Entry({ name, children }: { name: ReactNode; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-gray-600 dark:text-gray-400">{name}</dt>
      <dd className="break-words text-gray-900 tabular-nums dark:text-gray-100">{children}</dd>
    </div>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-4 first:mt-0">
      <h3 className="font-medium text-gray-900 dark:text-gray-100">{title}</h3>
      {children}
    </section>
  )
}

/** What the writer of a version recorded about it. */
export function VersionDetails({ id, version }: { id: number; version: string }) {
  const { data, error } = useVersion(id, version)
  if (error) {
    return (
      <p role="alert" className={NOTE}>
        The details could not be loaded ({error.message}).
      </p>
    )
  }
  if (!data) return <p className={NOTE}>Loading…</p>
  const { snapshot, written_by: writer } = data
  const { changes, others } = readRecorded(data.recorded)
  return (
    <div className="text-sm">
      <Group title="Version">
        <dl className={LIST}>
          <Entry name="Written by">{writer ?? 'Unknown'}</Entry>
          <Entry name="Made from">
            {snapshot.parent_id ? (
              <span className="font-mono text-xs break-all">{snapshot.parent_id}</span>
            ) : (
              'No other version'
            )}
          </Entry>
          <Entry name="Deleted rows that are still stored">{deletedText(snapshot)}</Entry>
        </dl>
      </Group>
      {changes.length > 0 && (
        <Group title="What it changed">
          <dl className={LIST}>
            {changes.map(([label, value], index) => (
              <Entry key={index} name={label}>
                {value}
              </Entry>
            ))}
          </dl>
        </Group>
      )}
      {others.length > 0 && (
        <Group title="Also recorded">
          <p className="text-xs text-gray-600 dark:text-gray-400">
            Under the names that the writer gave them.
          </p>
          <dl className={LIST}>
            {others.map(([name, value]) => (
              <Entry key={name} name={<span className="font-mono break-all">{name}</span>}>
                <span className="font-mono text-xs break-all">{value || 'empty text'}</span>
              </Entry>
            ))}
          </dl>
        </Group>
      )}
      {changes.length + others.length === 0 && (
        <p className={`mt-4 ${NOTE}`}>Its writer recorded nothing else.</p>
      )}
    </div>
  )
}

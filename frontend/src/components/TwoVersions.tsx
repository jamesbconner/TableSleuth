import type { Snapshot } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { TextLink } from '@/components/ui/TextLink'

function Version({ id, name, snapshot }: { id: number; name: string; snapshot: Snapshot }) {
  const { snapshot_id: version, committed_at: time } = snapshot
  return (
    <div className="min-w-0 px-4 py-3 text-sm sm:flex-1">
      <dt className="text-xs text-gray-600 dark:text-gray-400">{name}</dt>
      <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <TextLink
          to={`/tables/${id}/files?version=${version}`}
          className="font-mono text-xs break-all"
        >
          {version}
        </TextLink>
        {snapshot.is_current && <Badge tone="ocean">Current</Badge>}
        <span className="basis-full text-xs text-gray-600 dark:text-gray-400">
          {snapshot.operation ?? 'Unknown'},{' '}
          <time dateTime={time}>{new Date(time).toLocaleString()}</time>
        </span>
      </dd>
    </div>
  )
}

interface Props {
  id: number
  before: Snapshot
  after: Snapshot
  className?: string
}

/** Names the two versions of a table that are compared. */
export function TwoVersions({ id, before, after, className = 'card' }: Props) {
  return (
    <dl className={`${className} mt-3 divide-y sm:flex sm:divide-x sm:divide-y-0`}>
      <Version id={id} name="Before" snapshot={before} />
      <Version id={id} name="After" snapshot={after} />
    </dl>
  )
}

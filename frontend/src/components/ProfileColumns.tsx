import { useState } from 'react'
import type { ColumnProfile, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { ProfileCard } from '@/components/ProfileCard'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import type { StartProfile } from '@/hooks/useProfile'
import { isActive } from '@/hooks/useTasks'
import { formatBytes, formatCount } from '@/utils/format'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const AT_ONCE = 20
const ASK_ABOVE_BYTES = 1_000_000_000

/** The most that has to be downloaded from S3, or null when it is somewhere else. */
export type Download = number | 'unknown' | null

interface Column {
  name: string
  type?: string
}

interface PickerProps {
  columns: Column[]
  chosen: string[]
  onChange: (chosen: string[]) => void
}

function Picker({ columns, chosen, onChange }: PickerProps) {
  const [text, setText] = useState('')
  const wanted = text.trim().toLowerCase()
  const shown = columns.filter(({ name }) => name.toLowerCase().includes(wanted))
  const full = chosen.length >= AT_ONCE
  return (
    <fieldset className="mt-3">
      <legend className="sr-only">Columns to profile</legend>
      {columns.length > 8 && (
        <Input
          type="search"
          aria-label="Filter columns to profile"
          placeholder="Filter columns by name"
          className="mb-2 w-full sm:w-80"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      )}
      <div className="card grid max-h-60 gap-x-6 overflow-y-auto px-4 py-2 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map(({ name, type }) => {
          const picked = chosen.includes(name)
          return (
            <label key={name} className="flex items-baseline gap-2 py-1 text-sm">
              <input
                type="checkbox"
                checked={picked}
                disabled={full && !picked}
                onChange={() =>
                  onChange(picked ? chosen.filter((each) => each !== name) : [...chosen, name])
                }
              />
              <span className="min-w-0">
                <span className="font-mono text-xs break-all text-gray-900 dark:text-gray-100">
                  {name}
                </span>{' '}
                <span className="text-xs break-words text-gray-600 dark:text-gray-400">{type}</span>
              </span>
            </label>
          )
        })}
        {shown.length === 0 && <p className={NOTE}>No column matches.</p>}
      </div>
      {full && <p className={`mt-2 ${NOTE}`}>These are {AT_ONCE}, the most at once.</p>}
    </fieldset>
  )
}

interface Props {
  columns: Column[]
  profiles: ColumnProfile[]
  /** The newest task that profiled something here. */
  task: Task | undefined
  start: StartProfile
  download: Download
}

function LargeRead({ download, onDone }: { download: Download; onDone: (go: boolean) => void }) {
  return (
    <div className="card mt-3 flex flex-wrap items-center gap-2 px-4 py-3 text-sm">
      <p className="flex-1 basis-64 text-gray-900 dark:text-gray-100">
        {typeof download === 'number'
          ? `This reads up to ${formatBytes(download)}`
          : 'This reads a table of unknown size'}{' '}
        from S3, and parts of it can be read twice. AWS charges for data that leaves its region.
      </p>
      <Button autoFocus onClick={() => onDone(true)}>
        Read it
      </Button>
      <Button variant="quiet" onClick={() => onDone(false)}>
        Don’t read
      </Button>
    </div>
  )
}

function Choice({ columns, start, download }: Pick<Props, 'columns' | 'start' | 'download'>) {
  const [chosen, setChosen] = useState<string[]>([])
  const [asking, setAsking] = useState(false)
  const large = download === 'unknown' || (download !== null && download > ASK_ABOVE_BYTES)

  function begin() {
    setAsking(false)
    start.mutate(chosen, { onSuccess: () => setChosen([]) })
  }

  return (
    <>
      <Picker
        columns={columns}
        chosen={chosen}
        onChange={(next) => {
          setChosen(next)
          setAsking(false)
        }}
      />
      {asking ? (
        <LargeRead download={download} onDone={(go) => (go ? begin() : setAsking(false))} />
      ) : (
        <Button
          className="mt-3"
          disabled={chosen.length === 0 || start.isPending}
          onClick={() => (large ? setAsking(true) : begin())}
        >
          {chosen.length < 2
            ? 'Profile the column'
            : `Profile ${formatCount(chosen.length)} columns`}
        </Button>
      )}
      {start.error && (
        <p role="alert" className={ERROR}>
          This could not be started: {start.error.message}.
        </p>
      )}
    </>
  )
}

/** Lets the user choose columns, and shows what is in them. */
export function ProfileColumns({ columns, profiles, task, start, download }: Props) {
  const running = task && isActive(task)
  return (
    <>
      {running ? (
        <RunningTask task={task} label="Progress of the profile" />
      ) : (
        <Choice columns={columns} start={start} download={download} />
      )}
      {task?.status === 'failed' && (
        <p className={ERROR}>The columns could not be profiled: {task.progress_message}.</p>
      )}
      {profiles.length > 0 && (
        <div className="mt-4 space-y-3">
          {profiles.map((profile) => (
            <ProfileCard key={profile.name} profile={profile} />
          ))}
        </div>
      )}
    </>
  )
}

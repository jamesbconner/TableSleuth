import { useId, useState } from 'react'
import type { ColumnProfile, Task } from '@/api/types'
import { RunningTask } from '@/components/InspectionStatus'
import { LargeRead } from '@/components/LargeRead'
import { FoldedProfile, ProfileCard } from '@/components/ProfileCard'
import { SaveCsv } from '@/components/SaveCsv'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import type { StartProfile } from '@/hooks/useProfile'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { isActive } from '@/hooks/useTasks'
import { isLarge, type Download } from '@/utils/download'
import { formatCount } from '@/utils/format'
import { byRun } from '@/utils/profiles'
import { profilesCsv } from '@/utils/tableCsv'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const ERROR = 'mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]'
const AT_ONCE = 20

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
  /** The table's name or the file's path, and which version of a table. */
  place: string
  version?: string
}

function Choice({ columns, start, download }: Pick<Props, 'columns' | 'start' | 'download'>) {
  const [chosen, setChosen] = useState<string[]>([])
  const [asking, setAsking] = useState(false)
  const { button, close } = useReturnFocus()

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
        <LargeRead
          download={download}
          note="Parts of it can be read twice."
          onDone={(go) => (go ? begin() : close(() => setAsking(false)))}
        />
      ) : (
        <Button
          ref={button}
          className="mt-3"
          disabled={chosen.length === 0 || start.isPending}
          onClick={() => (isLarge(download) ? setAsking(true) : begin())}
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

/** What was read last, and below it what was read before that. */
function Found({ profiles }: { profiles: ColumnProfile[] }) {
  const { newest, earlier } = byRun(profiles)
  const earlierId = useId()
  return (
    <>
      <div className="mt-3 space-y-3">
        {newest.map((profile) => (
          <ProfileCard key={profile.name} profile={profile} />
        ))}
      </div>
      {earlier.length > 0 && (
        <section className="mt-6" aria-labelledby={earlierId}>
          <h3 id={earlierId} className="text-sm font-medium text-gray-900 dark:text-gray-100">
            Profiled earlier
          </h3>
          <div className="card mt-3 divide-y overflow-hidden">
            {earlier.map((profile) => (
              <FoldedProfile key={profile.name} profile={profile} />
            ))}
          </div>
        </section>
      )}
    </>
  )
}

/** Lets the user choose columns, and shows what is in them. */
export function ProfileColumns(props: Props) {
  const { columns, profiles, task, start, download, place, version } = props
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
        <div className="mt-4">
          <SaveCsv
            name={[place.split('/').pop(), 'profile', version].filter(Boolean).join('-')}
            text={() => profilesCsv(place, version ?? null, profiles)}
            className="-ml-2"
          />
          <Found profiles={profiles} />
        </div>
      )}
    </>
  )
}

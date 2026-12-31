import { useId, useState, type FormEvent } from 'react'
import type { Limit } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useLimits, useSaveLimits } from '@/hooks/useLimits'
import { formatCount } from '@/utils/format'
import { PageHeading } from '@/components/ui/PageHeading'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'
const UNITS: Record<Limit['unit'], { label: string; size: number }> = {
  count: { label: '', size: 1 },
  bytes: { label: 'MB', size: 1_000_000 },
  percent: { label: '%', size: 0.01 },
  times: { label: 'times', size: 1 },
}
const LEVELS = { low: 'Low', medium: 'Medium', high: 'High' }

type Texts = Record<string, string[]>

/** Rounds away what dividing adds, such as in 0.07 / 0.01. */
function shown(value: number, unit: Limit['unit']): number {
  return Number((value / UNITS[unit].size).toPrecision(12))
}

function stored(text: string, unit: Limit['unit']): number {
  return Number((Number(text) * UNITS[unit].size).toPrecision(15))
}

function toTexts(limits: Limit[], of: 'values' | 'defaults'): Texts {
  return Object.fromEntries(
    limits.map((each) => [each.name, each[of].map((value) => String(shown(value, each.unit)))]),
  )
}

function LimitRow({
  limit,
  texts,
  onChange,
}: {
  limit: Limit
  texts: string[]
  onChange: (texts: string[]) => void
}) {
  const id = useId()
  const { label } = UNITS[limit.unit]
  const defaults = limit.defaults.map((value) => formatCount(shown(value, limit.unit)))
  return (
    <div
      role="group"
      aria-labelledby={id}
      className="flex flex-wrap items-end gap-x-4 gap-y-2 px-4 py-3"
    >
      <div className="min-w-0 flex-1 basis-60">
        <p id={id} className="text-sm text-gray-900 dark:text-gray-100">
          {limit.label}
        </p>
        <p className="text-xs text-gray-600 dark:text-gray-400">
          Default: {defaults.join(', ')} {label}
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        {texts.map((text, place) => {
          const level = limit.levels[place] as keyof typeof LEVELS | undefined
          return (
            <label key={place} className="text-xs text-gray-600 dark:text-gray-400">
              {level ? LEVELS[level] : <span className="sr-only">{limit.label}</span>}
              <Input
                type="number"
                required
                min={0}
                step="any"
                className="block w-24 tabular-nums"
                value={text}
                onChange={(event) =>
                  onChange(texts.map((old, each) => (each === place ? event.target.value : old)))
                }
              />
            </label>
          )
        })}
        <span className={`w-10 pb-1.5 ${NOTE}`}>{label}</span>
      </div>
    </div>
  )
}

function LimitsForm({ limits }: { limits: Limit[] }) {
  const [texts, setTexts] = useState(() => toTexts(limits, 'values'))
  const save = useSaveLimits()
  const rules = [...new Set(limits.map((each) => each.rule))]

  function change(next: Texts) {
    setTexts(next)
    // What it said was about the earlier numbers.
    save.reset()
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(
      Object.fromEntries(
        limits.map(({ name, unit }) => [name, texts[name].map((text) => stored(text, unit))]),
      ),
    )
  }

  return (
    <form onSubmit={submit}>
      {rules.map((rule) => (
        <section key={rule} className="mt-6" aria-label={rule}>
          <h2 className="text-sm font-medium text-gray-900 dark:text-gray-100">{rule}</h2>
          <div className="card mt-2 divide-y">
            {limits
              .filter((each) => each.rule === rule)
              .map((each) => (
                <LimitRow
                  key={each.name}
                  limit={each}
                  texts={texts[each.name]}
                  onChange={(changed) => change({ ...texts, [each.name]: changed })}
                />
              ))}
          </div>
        </section>
      ))}
      <div className="sticky bottom-0 mt-6 flex flex-wrap items-center gap-2 border-t bg-gray-50 py-3 dark:bg-gray-950">
        <Button type="submit" disabled={save.isPending}>
          Save the limits
        </Button>
        <Button variant="quiet" onClick={() => change(toTexts(limits, 'defaults'))}>
          Fill in the defaults
        </Button>
        {save.isSuccess && (
          <p role="status" className={NOTE}>
            Saved. The next inspection of each table uses them.
          </p>
        )}
        {save.error && (
          <p
            role="alert"
            className="text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
          >
            Not saved. {save.error.message}.
          </p>
        )}
      </div>
    </form>
  )
}

export default function Limits() {
  const { data: limits, error } = useLimits()
  return (
    <>
      <p className="mb-3 text-sm">
        <TextLink to="/">Dashboard</TextLink>
      </p>
      <PageHeading title="Limits">Limits</PageHeading>
      <p className={`mt-1 max-w-prose ${NOTE}`}>
        How bad something has to be before it counts as a finding, for all tables. For a single
        table, dismiss the finding instead.
      </p>
      {error && !limits && (
        <p role="alert" className={`mt-4 ${NOTE}`}>
          The limits could not be loaded ({error.message}).
        </p>
      )}
      {!error && !limits && <p className={`mt-4 ${NOTE}`}>Loading…</p>}
      {limits && <LimitsForm limits={limits} />}
    </>
  )
}

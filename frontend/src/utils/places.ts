import type { Catalog } from '@/api/types'

/** What one check said. `off` means that it is not set up. */
export interface Check {
  state: 'checking' | 'ok' | 'failed' | 'off'
  error?: string
}

export interface CatalogCheck extends Check {
  name: string
  kind: Catalog['kind']
}

/** Where tables can be, in the order that is shown, with the kinds of catalogs for each place. */
export const PLACES = [
  { name: 'AWS', kinds: ['glue', 's3tables'] },
  { name: 'Local', kinds: ['sqlite'] },
  // They can be anywhere.
  { name: 'REST', kinds: ['rest'] },
  { name: 'Other', kinds: ['unsupported'] },
] as const satisfies { name: string; kinds: Catalog['kind'][] }[]

const KINDS: Catalog['kind'][] = PLACES.flatMap(({ kinds }) => [...kinds])

/** Puts catalogs of the same place and kind together. Those of one kind keep their order. */
export function byPlace(catalogs: Catalog[]): Catalog[] {
  return [...catalogs].sort(
    (first, second) => KINDS.indexOf(first.kind) - KINDS.indexOf(second.kind),
  )
}

/** Whether TableSleuth reaches a place. */
export interface Place {
  name: string
  state: 'checking' | 'ok' | 'failed'
  text: string
}

function count(catalogs: CatalogCheck[]): string {
  return `${catalogs.length} ${catalogs.length === 1 ? 'catalog' : 'catalogs'}`
}

function describe(
  own: Check,
  working: string,
  catalogs: CatalogCheck[],
): Omit<Place, 'name'> | undefined {
  // Its catalogs then fail for the same reason.
  if (own.state === 'failed') return { state: 'failed', text: own.error ?? 'Not reachable' }
  const failed = catalogs.filter(({ state }) => state === 'failed')
  if (failed.length === 1) {
    return { state: 'failed', text: `${failed[0].name}: ${failed[0].error ?? 'Not reachable'}` }
  }
  if (failed.length > 1) {
    return { state: 'failed', text: `${failed.length} of ${count(catalogs)} can’t be used` }
  }
  if (catalogs.length === 0) {
    // Until it answers, nobody knows whether it is used at all.
    return own.state === 'ok' ? { state: 'ok', text: working } : undefined
  }
  if ([own, ...catalogs].some(({ state }) => state === 'checking')) {
    return { state: 'checking', text: 'Checking…' }
  }
  return {
    state: 'ok',
    text: own.state === 'ok' ? `${working}, ${count(catalogs)}` : `${count(catalogs)} connected`,
  }
}

const OFF: Check = { state: 'off' }

/** Sums up the connections by the place where the tables are. Leaves out what is not set up. */
export function placesOf(aws: Check, local: Check, catalogs: CatalogCheck[]): Place[] {
  const own = {
    AWS: [aws, 'Connected'],
    Local: [local, 'Folder readable'],
    REST: [OFF, ''],
    Other: [OFF, ''],
  } as const
  return PLACES.flatMap(({ name, kinds }) => {
    const [check, working] = own[name]
    const here = catalogs.filter(({ kind }) => (kinds as readonly string[]).includes(kind))
    const about = describe(check, working, here)
    return about ? [{ name, ...about }] : []
  })
}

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

/** Where tables can be, and whether TableSleuth reaches it. */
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
  const of = (...kinds: Catalog['kind'][]) => catalogs.filter(({ kind }) => kinds.includes(kind))
  const places = [
    { name: 'AWS', about: describe(aws, 'Connected', of('glue', 's3tables')) },
    { name: 'Local', about: describe(local, 'Folder readable', of('sqlite')) },
    // They can be anywhere.
    { name: 'REST', about: describe(OFF, '', of('rest')) },
    { name: 'Other', about: describe(OFF, '', of('unsupported')) },
  ]
  return places.flatMap(({ name, about }) => (about ? [{ name, ...about }] : []))
}

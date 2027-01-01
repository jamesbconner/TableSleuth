import { expect, test } from 'vitest'
import { placesOf, type CatalogCheck, type Check } from '@/utils/places'

const ok: Check = { state: 'ok' }
const off: Check = { state: 'off' }

function catalog(name: string, kind: CatalogCheck['kind'], check: Check = ok): CatalogCheck {
  return { name, kind, ...check }
}

function shown(...given: Parameters<typeof placesOf>) {
  return placesOf(...given).map(({ name, state, text }) => `${name} (${state}) ${text}`)
}

test('catalogs are counted where their tables are', () => {
  const catalogs = [
    catalog('a', 'glue'),
    catalog('b', 's3tables'),
    catalog('c', 'sqlite'),
    catalog('d', 'rest'),
  ]
  expect(shown(ok, ok, catalogs)).toEqual([
    'AWS (ok) Connected, 2 catalogs',
    'Local (ok) Folder readable, 1 catalog',
    'REST (ok) 1 catalog connected',
  ])
})

test('what is not set up is left out, also while it is not known', () => {
  expect(shown(off, ok, [])).toEqual(['Local (ok) Folder readable'])
  expect(shown({ state: 'checking' }, off, [])).toEqual([])
  // Its catalog can have credentials of its own.
  expect(shown(off, off, [catalog('a', 'glue')])).toEqual(['AWS (ok) 1 catalog connected'])
})

test('a failure is shown once, with its reason', () => {
  const expired: Check = { state: 'failed', error: 'Expired' }
  const lake = catalog('lake', 'glue', { state: 'failed', error: 'No permission' })
  const fine = catalog('fine', 'glue')
  expect(shown(expired, off, [lake, fine])).toEqual(['AWS (failed) Expired'])
  expect(shown(ok, off, [lake, fine])).toEqual(['AWS (failed) lake: No permission'])
  expect(shown(ok, off, [lake, { ...lake, name: 'other' }, fine])).toEqual([
    'AWS (failed) 2 of 3 catalogs can’t be used',
  ])
})

test('a place is not called connected before all of it is', () => {
  const slow = catalog('slow', 'glue', { state: 'checking' })
  expect(shown(ok, off, [catalog('a', 'glue'), slow])).toEqual(['AWS (checking) Checking…'])
})

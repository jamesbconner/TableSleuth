/// <reference types="node" />
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'

// Read from disk: vitest blanks CSS imports (including ?raw), and the app
// tsconfig has no Node types, hence the reference above.
const css = readFileSync(path.resolve(import.meta.dirname, '../../index.css'), 'utf8')

describe('index.css', () => {
  // Regression: a star-slash pair inside the opening comment (e.g. in a utility
  // glob) ended the comment early, so the @theme gray overrides were silently
  // dropped and the app rendered Tailwind's stock grays.
  it('closes the palette comment immediately before the @theme block', () => {
    const start = css.indexOf('/*')
    const end = css.indexOf('*/', start + 2)

    expect(start).toBeGreaterThanOrEqual(0)
    expect(
      css
        .slice(end + 2)
        .trimStart()
        .startsWith('@theme'),
    ).toBe(true)
  })

  it('overrides the gray scale inside @theme', () => {
    const theme = css.slice(css.indexOf('@theme'))

    expect(theme).toMatch(/--color-gray-500:\s*#5c6c7c/)
    expect(theme).toMatch(/--color-gray-900:\s*#121922/)
  })
})

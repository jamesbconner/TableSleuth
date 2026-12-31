import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import axe from 'axe-core'
import { afterEach, expect, vi } from 'vitest'

// Checks what each test leaves on the screen, so new pages and states can't be forgotten. The colors
// need a real browser, and tests show parts of pages, without the frame around them.
const RULES = { 'color-contrast': { enabled: false }, region: { enabled: false } }

// Runs before Testing Library's own cleanup, because that was registered earlier, by the import.
afterEach(async () => {
  try {
    if (document.body.childElementCount === 0) return
    vi.useRealTimers()
    const { violations } = await axe.run(document.body, { rules: RULES })
    const found = violations.map(({ id, help, nodes }) => `${id}: ${help}\n  ${nodes[0].html}`)
    expect(found, 'Accessibility').toEqual([])
  } finally {
    // Or a failure here would also fail the next test.
    cleanup()
  }
})

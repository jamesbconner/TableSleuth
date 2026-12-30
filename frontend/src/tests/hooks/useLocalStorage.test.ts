import { renderHook, act } from '@testing-library/react'
import { describe, test, expect, beforeEach } from 'vitest'
import { useLocalStorageState } from '@/hooks/useLocalStorage'

describe('useLocalStorageState', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  test('returns the default value when the key is absent', () => {
    const { result } = renderHook(() => useLocalStorageState('test.key', { count: 0 }))
    expect(result.current[0]).toEqual({ count: 0 })
  })

  test('restores a previously stored value', () => {
    window.localStorage.setItem('test.key', JSON.stringify({ count: 5 }))
    const { result } = renderHook(() => useLocalStorageState('test.key', { count: 0 }))
    expect(result.current[0]).toEqual({ count: 5 })
  })

  test('writes through on set and updates the returned value', () => {
    const { result } = renderHook(() => useLocalStorageState('test.key', { count: 0 }))
    act(() => {
      result.current[1]({ count: 9 })
    })
    expect(result.current[0]).toEqual({ count: 9 })
    expect(JSON.parse(window.localStorage.getItem('test.key')!)).toEqual({ count: 9 })
  })

  test('falls back to the default when stored JSON is malformed', () => {
    window.localStorage.setItem('test.key', 'not valid json{')
    const { result } = renderHook(() => useLocalStorageState('test.key', { count: 0 }))
    expect(result.current[0]).toEqual({ count: 0 })
  })

  test('merges a partial stored object with the default rather than replacing it', () => {
    // Simulates a stored value from before a new field (e.g. `limit`) was
    // added to the prefs shape — the missing field must fall back to the
    // default instead of becoming undefined.
    window.localStorage.setItem('test.key', JSON.stringify({ sort: 'release' }))
    const { result } = renderHook(() =>
      useLocalStorageState('test.key', { sort: 'tracked', limit: 12 }),
    )
    expect(result.current[0]).toEqual({ sort: 'release', limit: 12 })
  })

  describe('override', () => {
    test('is applied over the stored value, keeping the other stored fields', () => {
      window.localStorage.setItem('test.key', JSON.stringify({ a: 1, b: 2 }))
      const { result } = renderHook(() =>
        useLocalStorageState('test.key', { a: 0, b: 0 }, { a: 9 }),
      )
      expect(result.current[0]).toEqual({ a: 9, b: 2 })
    })

    test('is applied over the default when nothing is stored', () => {
      const { result } = renderHook(() =>
        useLocalStorageState('test.key', { a: 0, b: 0 }, { b: 7 }),
      )
      expect(result.current[0]).toEqual({ a: 0, b: 7 })
    })

    test('is not written to storage until the next set', () => {
      window.localStorage.setItem('test.key', JSON.stringify({ a: 1, b: 2 }))
      const { result } = renderHook(() =>
        useLocalStorageState('test.key', { a: 0, b: 0 }, { a: 9 }),
      )
      expect(JSON.parse(window.localStorage.getItem('test.key')!)).toEqual({ a: 1, b: 2 })

      act(() => {
        result.current[1]({ ...result.current[0], b: 5 })
      })
      expect(JSON.parse(window.localStorage.getItem('test.key')!)).toEqual({ a: 9, b: 5 })
    })

    test('does not change behavior when omitted or undefined', () => {
      window.localStorage.setItem('test.key', JSON.stringify({ a: 1, b: 2 }))
      const { result } = renderHook(() =>
        useLocalStorageState('test.key', { a: 0, b: 0 }, undefined),
      )
      expect(result.current[0]).toEqual({ a: 1, b: 2 })
    })
  })
})

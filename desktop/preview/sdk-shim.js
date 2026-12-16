/**
 * Stand-in for '@hermes/plugin-sdk' when the panel runs outside Hermes Desktop.
 * Only what desktop/plugin.js imports. Data calls go to the real Optic backend
 * (mounted by serve.py at /api/plugins/optic); Hermes chat hand-off is unavailable.
 */
import { useCallback, useEffect, useReducer, useRef } from 'react'

export const ROUTES_AREA = 'routes'
export const SIDEBAR_NAV_AREA = 'sidebar-nav'
export const PALETTE_AREA = 'palette'

const NO_HERMES = 'Hermes chat is not available in the preview. Open Optic inside Hermes Desktop to use this.'

export const host = {
  navigate: () => {},
  state: { profile: { get: () => null }, connectionId: { get: () => 'local' } },
  profileRoutes: async () => { throw new Error(NO_HERMES) },
  requestProfile: async () => { throw new Error(NO_HERMES) },
  openSession: async () => { throw new Error(NO_HERMES) }
}

/* A small query cache: enough of react-query's surface for this panel. */
const cache = new Map()
const keyOf = k => JSON.stringify(k)

function entry(key) {
  let e = cache.get(key)
  if (!e) {
    e = { data: undefined, error: null, status: 'idle', fetchedAt: 0, promise: null, fn: null, retry: 0, listeners: new Set() }
    cache.set(key, e)
  }
  return e
}

function notify(e) {
  e.listeners.forEach(l => l())
}

async function run(e) {
  if (e.promise) return e.promise
  if (e.status !== 'success') e.status = 'loading'
  notify(e)
  e.promise = (async () => {
    let attempt = 0
    for (;;) {
      try {
        e.data = await e.fn()
        e.error = null
        e.status = 'success'
        e.fetchedAt = Date.now()
        break
      } catch (err) {
        if (attempt++ >= (e.retry || 0)) {
          e.error = err
          e.status = 'error'
          break
        }
      }
    }
    e.promise = null
    notify(e)
    return e.data
  })()
  return e.promise
}

export function useQuery({ queryKey, queryFn, enabled = true, retry = 0, staleTime = 0 }) {
  const key = keyOf(queryKey)
  const e = entry(key)
  e.fn = queryFn
  e.retry = retry === true ? 3 : Number(retry) || 0
  const [, bump] = useReducer(x => x + 1, 0)
  useEffect(() => {
    e.listeners.add(bump)
    return () => e.listeners.delete(bump)
  }, [key])
  useEffect(() => {
    if (enabled && !e.promise && (e.status === 'idle' || Date.now() - e.fetchedAt > staleTime)) run(e)
  }, [key, enabled])
  const refetch = useCallback(() => run(e), [key])
  return {
    data: e.data,
    error: e.error,
    status: e.status,
    isLoading: enabled && e.status === 'loading' && e.data === undefined,
    isFetching: Boolean(e.promise),
    isError: e.status === 'error',
    isSuccess: e.status === 'success',
    refetch
  }
}

const matches = (prefix, key) => {
  const p = JSON.parse(keyOf(prefix))
  const k = JSON.parse(key)
  return Array.isArray(k) && p.every((v, i) => JSON.stringify(v) === JSON.stringify(k[i]))
}

const client = {
  async invalidateQueries({ queryKey } = {}) {
    const jobs = []
    for (const [key, e] of cache) {
      if (!queryKey || matches(queryKey, key)) {
        e.fetchedAt = 0
        if (e.fn && e.listeners.size) jobs.push(run(e))
      }
    }
    await Promise.all(jobs)
  },
  setQueryData(queryKey, updater) {
    const e = entry(keyOf(queryKey))
    e.data = typeof updater === 'function' ? updater(e.data) : updater
    e.status = 'success'
    e.fetchedAt = Date.now()
    notify(e)
  },
  getQueryData(queryKey) {
    return cache.get(keyOf(queryKey))?.data
  },
  removeQueries({ queryKey } = {}) {
    for (const key of [...cache.keys()]) if (!queryKey || matches(queryKey, key)) cache.delete(key)
  }
}

export function useQueryClient() {
  return useRef(client).current
}

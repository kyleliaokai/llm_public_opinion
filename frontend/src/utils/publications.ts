import type { PublicationDataset, ResultPublications } from '@/api/types'

type Subscriber = { datasets: readonly PublicationDataset[]; refresh: (reset: boolean) => void }
const REFRESH_INTERVAL = 60_000

export function createPublicationPoller(load: (signal: AbortSignal) => Promise<ResultPublications>) {
  const subscribers = new Set<Subscriber>()
  let previous: ResultPublications | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let timeout: ReturnType<typeof setTimeout> | undefined
  let controller: AbortController | undefined
  let generation = 0
  let failures = 0
  let stream: EventSource | undefined
  let pending: ResultPublications | null = null
  let refreshTimer: ReturnType<typeof setTimeout> | undefined
  let lastRefresh = 0

  function receive(next: ResultPublications) {
    failures = 0
    pending = next
    if (previous !== null && previous.identity !== next.identity) {
      clearTimeout(refreshTimer)
      refreshTimer = undefined
      pending = null
      publish(next)
      return
    }
    if (refreshTimer !== undefined) return
    refreshTimer = setTimeout(() => {
      refreshTimer = undefined
      if (!pending || document.hidden || !subscribers.size) return
      const latest = pending
      pending = null
      publish(latest)
    }, Math.max(0, REFRESH_INTERVAL - (Date.now() - lastRefresh)))
  }

  function publish(next: ResultPublications) {
    const reset = previous !== null && previous.identity !== next.identity
    const changed = new Set<PublicationDataset>()
    for (const dataset of ['daily_count', 'domestic', 'overseas', 'veracity', 'ingest'] as const) {
      const before = previous?.datasets[dataset]
      const after = next.datasets[dataset]
      if (reset || (before ? before.revision !== after?.revision || before.published_at !== after?.published_at
        : (after?.revision ?? 0) > 0)) changed.add(dataset)
    }
    previous = next
    failures = 0
    lastRefresh = Date.now()
    for (const subscriber of [...subscribers]) {
      if (subscribers.has(subscriber) && subscriber.datasets.some((dataset) => changed.has(dataset))) {
        subscriber.refresh(reset)
      }
    }
  }

  function pause() {
    generation += 1
    clearTimeout(timer)
    clearTimeout(timeout)
    clearTimeout(refreshTimer)
    refreshTimer = undefined
    controller?.abort()
    controller = undefined
    stream?.close()
    stream = undefined
  }

  function connect() {
    if (!subscribers.size || document.hidden) return
    if (typeof EventSource === 'undefined') {
      void check()
      return
    }
    const connection = new EventSource('/api/ingest/events')
    stream = connection
    connection.addEventListener('publications', (event) => {
      if (stream !== connection) return
      try {
        const next = JSON.parse((event as MessageEvent).data) as ResultPublications
        if (!next.identity || !next.datasets) return
        generation += 1
        controller?.abort()
        controller = undefined
        clearTimeout(timeout)
        clearTimeout(timer)
        receive(next)
      } catch {
        void check()
      }
    })
    connection.onerror = () => { if (stream === connection) void check() }
    timer = setTimeout(() => { void check() }, 10_000)
  }

  async function check() {
    if (!subscribers.size || document.hidden || controller) return
    clearTimeout(timer)
    const current = ++generation
    const request = new AbortController()
    controller = request
    timeout = setTimeout(() => request.abort(), 10_000)
    try {
      const next = await load(request.signal)
      if (current !== generation || request.signal.aborted) return
      receive(next)
    } catch {
      if (current === generation) failures += 1
    } finally {
      if (current === generation) {
        clearTimeout(timeout)
        controller = undefined
        if (subscribers.size && !document.hidden && (!stream || stream.readyState !== 1)) {
          timer = setTimeout(() => { void check() }, Math.min(REFRESH_INTERVAL * 2 ** Math.min(failures, 2), 240_000))
        }
      }
    }
  }

  function visibilityChanged() {
    pause()
    if (!document.hidden) connect()
  }

  return {
    subscribe(datasets: readonly PublicationDataset[], refresh: (reset: boolean) => void) {
      const subscriber = { datasets, refresh }
      subscribers.add(subscriber)
      if (subscribers.size === 1) {
        lastRefresh = Date.now()
        document.addEventListener('visibilitychange', visibilityChanged)
        connect()
      }
      return () => {
        subscribers.delete(subscriber)
        if (!subscribers.size) {
          pause()
          document.removeEventListener('visibilitychange', visibilityChanged)
          previous = null
          pending = null
          failures = 0
        }
      }
    },
  }
}

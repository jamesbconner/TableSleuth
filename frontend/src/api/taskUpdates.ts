const FIRST_RETRY_MS = 1_000
const LONGEST_RETRY_MS = 15_000

interface Handlers {
  onConnected: () => void
  onDisconnected: () => void
  onTaskChanged: () => void
}

/** Listens for changed tasks, connecting again whenever the connection is lost. */
export function listenForTaskUpdates(handlers: Handlers): () => void {
  let socket: WebSocket
  let retryTimer: ReturnType<typeof setTimeout> | undefined
  let retryDelay = FIRST_RETRY_MS
  let stopped = false

  function connect() {
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
    socket = new WebSocket(`${scheme}://${location.host}/api/ws/tasks`)
    socket.onopen = () => {
      if (stopped) return socket.close()
      retryDelay = FIRST_RETRY_MS
      handlers.onConnected()
    }
    socket.onmessage = () => {
      if (!stopped) handlers.onTaskChanged()
    }
    // Also called when connecting fails.
    socket.onclose = () => {
      if (stopped) return
      handlers.onDisconnected()
      retryTimer = setTimeout(connect, retryDelay)
      retryDelay = Math.min(retryDelay * 2, LONGEST_RETRY_MS)
    }
  }

  connect()
  return () => {
    stopped = true
    clearTimeout(retryTimer)
    // Closing while still connecting logs a browser warning, so onopen does it instead.
    if (socket.readyState === WebSocket.OPEN) socket.close()
  }
}

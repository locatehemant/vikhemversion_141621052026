import { create } from 'zustand'
import type { Strategy } from '@/types'
import { strategiesApi } from '@/api'
import { getToken } from '@/api/client'

interface LiveUpdate {
  strategy_id: string
  signal_id?: string
  instrument: string
  direction: 'long' | 'short'
  entry?: number
  stop_loss?: number
  target?: number
  quantity?: number
  rr_ratio?: number
  valid_until?: string  // STV-1: ISO timestamp
}

interface StrategyAlert {
  strategy_id: string
  event: string
  message: string
  severity: 'info' | 'warning' | 'error'
  timestamp: string
}

interface StrategyState {
  strategies: Strategy[]
  isLoading: boolean
  wsConnected: boolean
  pendingSignals: Record<string, LiveUpdate>   // strategy_id → latest pending signal
  recentTrades: Record<string, LiveUpdate>     // strategy_id → latest opened trade
  strategyAlerts: Record<string, StrategyAlert>  // strategy_id → latest alert
  fetch: () => Promise<void>
  toggle: (id: string, active: boolean) => Promise<void>
  remove: (id: string) => Promise<void>
  clearPendingSignal: (strategyId: string) => void
  clearAlert: (strategyId: string) => void
  connectWebSocket: (userId: string) => void
  disconnectWebSocket: () => void
  handleWsMessage: (channel: string, data: unknown) => void
  pruneExpiredSignals: () => void
}

let _ws: WebSocket | null = null
let _reconnectTimer: ReturnType<typeof setTimeout> | null = null
let _pruneInterval: ReturnType<typeof setInterval> | null = null

// F-6: Exponential backoff config
const RECONNECT_BASE_MS = 1000
const RECONNECT_MAX_MS = 30000

function connectWs(userId: string, onMessage: (channel: string, data: unknown) => void, onStatusChange: (connected: boolean) => void, attempt = 0) {
  if (_reconnectTimer) clearTimeout(_reconnectTimer)

  const token = getToken()
  if (!token) return  // Not authenticated

  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const url = `${protocol}//${window.location.host}/ws/${userId}?token=${encodeURIComponent(token)}`

  _ws = new WebSocket(url)

  _ws.onopen = () => {
    onStatusChange(true)
    attempt = 0  // reset backoff on successful connection
    console.log('[WS] Connected')
  }

  _ws.onmessage = (event) => {
    // F-9: Log parse errors rather than silently swallowing them
    try {
      const msg = JSON.parse(event.data)
      onMessage(msg.channel, msg.data)
    } catch (err) {
      console.error('[WS] Message parse error:', err, '| raw:', event.data?.slice?.(0, 200))
    }
  }

  _ws.onclose = () => {
    onStatusChange(false)
    // F-6: Exponential backoff reconnect
    const backoff = Math.min(RECONNECT_BASE_MS * Math.pow(2, attempt), RECONNECT_MAX_MS)
    const jitter = Math.random() * 500
    console.log(`[WS] Disconnected. Reconnecting in ${Math.round(backoff + jitter)}ms (attempt ${attempt + 1})`)
    _reconnectTimer = setTimeout(
      () => connectWs(userId, onMessage, onStatusChange, attempt + 1),
      backoff + jitter,
    )
  }

  _ws.onerror = (err) => {
    console.error('[WS] Error:', err)
  }
}

export const useStrategyStore = create<StrategyState>((set, get) => ({
  strategies: [],
  isLoading: false,
  wsConnected: false,
  pendingSignals: {},
  recentTrades: {},
  strategyAlerts: {},

  clearPendingSignal: (strategyId: string) => {
    set((s) => ({
      pendingSignals: Object.fromEntries(
        Object.entries(s.pendingSignals).filter(([k]) => k !== strategyId)
      ),
    }))
  },

  clearAlert: (strategyId: string) => {
    set((s) => ({
      strategyAlerts: Object.fromEntries(
        Object.entries(s.strategyAlerts).filter(([k]) => k !== strategyId)
      ),
    }))
  },

  fetch: async () => {
    set({ isLoading: true })
    try {
      const { data } = await strategiesApi.list()
      set({ strategies: data, isLoading: false })
    } catch {
      set({ isLoading: false })
    }
  },

  toggle: async (id, active) => {
    try {
      await strategiesApi.toggle(id, active)
      set((s) => ({
        strategies: s.strategies.map((st) =>
          st.id === id ? { ...st, is_active: active } : st
        ),
      }))
    } catch (err) {
      const { toast } = await import('react-hot-toast')
      const msg = err instanceof Error ? err.message : 'Failed to toggle strategy'
      toast.error(msg)
    }
  },

  remove: async (id) => {
    await strategiesApi.delete(id)
    set((s) => ({ strategies: s.strategies.filter((st) => st.id !== id) }))
  },

  connectWebSocket: (userId: string) => {
    connectWs(
      userId,
      (channel, data) => get().handleWsMessage(channel, data),
      (connected) => set({ wsConnected: connected }),
    )
    // STV-4: Client-side prune of expired signals every 30 seconds
    if (_pruneInterval) clearInterval(_pruneInterval)
    _pruneInterval = setInterval(() => get().pruneExpiredSignals(), 30_000)
  },

  disconnectWebSocket: () => {
    if (_reconnectTimer) clearTimeout(_reconnectTimer)
    if (_pruneInterval) clearInterval(_pruneInterval)
    _ws?.close()
    _ws = null
    set({ wsConnected: false })
  },

  // STV-4: Remove signals whose valid_until has passed from local store
  pruneExpiredSignals: () => {
    const now = Date.now()
    set((s) => ({
      pendingSignals: Object.fromEntries(
        Object.entries(s.pendingSignals).filter(([, sig]) => {
          if (!sig.valid_until) return true
          return new Date(sig.valid_until).getTime() > now
        })
      ),
    }))
  },

  handleWsMessage: (channel: string, data: unknown) => {
    // Normalise — data may arrive already parsed or as a JSON string
    let payload: unknown
    if (typeof data === 'string') {
      try {
        payload = JSON.parse(data)
      } catch (err) {
        // F-9: Log parse errors
        console.error('[WS] handleWsMessage parse error:', err, '| raw:', (data as string).slice(0, 200))
        return
      }
    } else {
      payload = data
    }
    if (!payload) return

    const p = payload as Record<string, unknown>

    // STV-4: Handle server-pushed signal expiry events
    if (p.event === 'signal_expired' && p.signal_id) {
      set((s) => ({
        pendingSignals: Object.fromEntries(
          Object.entries(s.pendingSignals).filter(([, sig]) => sig.signal_id !== p.signal_id)
        ),
      }))
      return
    }

    if (channel.startsWith('signals:')) {
      const update = payload as LiveUpdate
      if (p.event === 'signal_generated') {
        set((s) => ({
          pendingSignals: { ...s.pendingSignals, [update.strategy_id]: update },
        }))
      }
    } else if (channel.startsWith('alerts:')) {
      // A trade was auto-executed or strategy failed
      const update = payload as LiveUpdate
      if (p.event === 'trade_opened' || p.event === 'order_filled') {
        set((s) => ({
          recentTrades: { ...s.recentTrades, [update.strategy_id]: update },
          pendingSignals: Object.fromEntries(
            Object.entries(s.pendingSignals).filter(([k]) => k !== update.strategy_id)
          ),
        }))
      } else if (p.event === 'trade_closed') {
        // Trade closed (SL/target/exit rule) — remove from recent trades, trigger re-fetch
        const stratId = (p.strategy_id as string) || update.strategy_id
        set((s) => ({
          recentTrades: Object.fromEntries(
            Object.entries(s.recentTrades).filter(([k]) => k !== stratId)
          ),
        }))
      } else if (p.event === 'strategy_failed') {
        // Mark strategy as inactive in local state (R-2)
        set((s) => ({
          strategies: s.strategies.map((st) =>
            st.id === (p.strategy_id as string) ? { ...st, is_active: false } : st
          ),
        }))
      } else if (
        p.event === 'data_source_unhealthy' ||
        p.event === 'insufficient_balance' ||
        p.event === 'broker_token_missing'
      ) {
        // 6.2: Surface silent failures as strategy-level alerts
        const alert: StrategyAlert = {
          strategy_id: p.strategy_id as string,
          event: p.event as string,
          message: (p.message as string) || 'Unknown error',
          severity: (p.severity as StrategyAlert['severity']) || 'warning',
          timestamp: (p.timestamp as string) || new Date().toISOString(),
        }
        set((s) => ({
          strategyAlerts: { ...s.strategyAlerts, [alert.strategy_id]: alert },
        }))
      }
    }
  },
}))


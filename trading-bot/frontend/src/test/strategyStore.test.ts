import { describe, it, expect, vi, beforeEach } from 'vitest'

// Mock API
const mockList = vi.fn()
const mockToggle = vi.fn()
const mockDelete = vi.fn()
vi.mock('@/api', () => ({
  strategiesApi: {
    list: () => mockList(),
    toggle: (id: string, active: boolean) => mockToggle(id, active),
    delete: (id: string) => mockDelete(id),
  },
}))

vi.mock('@/api/client', () => ({
  getToken: () => 'mock-token',
  setToken: vi.fn(),
  clearToken: vi.fn(),
}))

// Stub WebSocket
class MockWebSocket {
  onopen: (() => void) | null = null
  onmessage: ((e: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  onerror: (() => void) | null = null
  close = vi.fn()
}
vi.stubGlobal('WebSocket', MockWebSocket)

import { useStrategyStore } from '@/stores/strategyStore'

describe('strategyStore', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useStrategyStore.setState({
      strategies: [],
      isLoading: false,
      wsConnected: false,
      pendingSignals: {},
      recentTrades: {},
    })
  })

  it('initializes with empty state', () => {
    const s = useStrategyStore.getState()
    expect(s.strategies).toEqual([])
    expect(s.isLoading).toBe(false)
    expect(s.wsConnected).toBe(false)
    expect(s.pendingSignals).toEqual({})
    expect(s.recentTrades).toEqual({})
  })

  it('fetch loads strategies', async () => {
    const strategies = [
      { id: '1', name: 'EMA', is_active: true },
      { id: '2', name: 'RSI', is_active: false },
    ]
    mockList.mockResolvedValue({ data: strategies })

    await useStrategyStore.getState().fetch()

    expect(useStrategyStore.getState().strategies).toEqual(strategies)
    expect(useStrategyStore.getState().isLoading).toBe(false)
  })

  it('fetch sets isLoading', async () => {
    let resolveList: Function
    mockList.mockImplementation(() => new Promise(r => { resolveList = r }))

    const fetchPromise = useStrategyStore.getState().fetch()
    expect(useStrategyStore.getState().isLoading).toBe(true)

    resolveList!({ data: [] })
    await fetchPromise
  })

  it('fetch handles error gracefully', async () => {
    mockList.mockRejectedValue(new Error('Network error'))

    await useStrategyStore.getState().fetch()

    expect(useStrategyStore.getState().strategies).toEqual([])
    expect(useStrategyStore.getState().isLoading).toBe(false)
  })

  it('toggle updates strategy is_active', async () => {
    useStrategyStore.setState({
      strategies: [{ id: '1', name: 'EMA', is_active: false } as any],
    })
    mockToggle.mockResolvedValue({})

    await useStrategyStore.getState().toggle('1', true)

    expect(useStrategyStore.getState().strategies[0].is_active).toBe(true)
    expect(mockToggle).toHaveBeenCalledWith('1', true)
  })

  it('remove deletes strategy from list', async () => {
    useStrategyStore.setState({
      strategies: [
        { id: '1', name: 'EMA' } as any,
        { id: '2', name: 'RSI' } as any,
      ],
    })
    mockDelete.mockResolvedValue({})

    await useStrategyStore.getState().remove('1')

    expect(useStrategyStore.getState().strategies).toHaveLength(1)
    expect(useStrategyStore.getState().strategies[0].id).toBe('2')
  })

  it('handleWsMessage adds signal', () => {
    const signal = {
      strategy_id: 's1',
      instrument: 'NIFTY',
      direction: 'long',
      entry: 100,
      valid_until: new Date(Date.now() + 60000).toISOString(),
    }

    useStrategyStore.getState().handleWsMessage('signals:user1', signal)

    expect(useStrategyStore.getState().pendingSignals['s1']).toBeDefined()
    expect(useStrategyStore.getState().pendingSignals['s1'].instrument).toBe('NIFTY')
  })

  it('handleWsMessage handles trade_opened event', () => {
    useStrategyStore.setState({
      pendingSignals: { s1: { strategy_id: 's1', instrument: 'NIFTY', direction: 'long' as const } },
    })

    useStrategyStore.getState().handleWsMessage('alerts:user1', {
      event: 'trade_opened',
      strategy_id: 's1',
      instrument: 'NIFTY',
      direction: 'long',
    })

    // Signal removed, trade added
    expect(useStrategyStore.getState().pendingSignals['s1']).toBeUndefined()
    expect(useStrategyStore.getState().recentTrades['s1']).toBeDefined()
  })

  it('handleWsMessage handles strategy_failed event', () => {
    useStrategyStore.setState({
      strategies: [{ id: 's1', name: 'EMA', is_active: true } as any],
    })

    useStrategyStore.getState().handleWsMessage('alerts:user1', {
      event: 'strategy_failed',
      strategy_id: 's1',
    })

    expect(useStrategyStore.getState().strategies[0].is_active).toBe(false)
  })

  it('handleWsMessage handles signal_expired event', () => {
    useStrategyStore.setState({
      pendingSignals: {
        s1: { strategy_id: 's1', signal_id: 'sig1', instrument: 'NIFTY', direction: 'long' as const },
      },
    })

    useStrategyStore.getState().handleWsMessage('signals:user1', {
      event: 'signal_expired',
      signal_id: 'sig1',
    })

    expect(Object.keys(useStrategyStore.getState().pendingSignals)).toHaveLength(0)
  })

  it('pruneExpiredSignals removes old signals', () => {
    const expired = new Date(Date.now() - 60000).toISOString()
    const valid = new Date(Date.now() + 60000).toISOString()

    useStrategyStore.setState({
      pendingSignals: {
        s1: { strategy_id: 's1', instrument: 'NIFTY', direction: 'long' as const, valid_until: expired },
        s2: { strategy_id: 's2', instrument: 'BANKNIFTY', direction: 'short' as const, valid_until: valid },
      },
    })

    useStrategyStore.getState().pruneExpiredSignals()

    expect(Object.keys(useStrategyStore.getState().pendingSignals)).toHaveLength(1)
    expect(useStrategyStore.getState().pendingSignals['s2']).toBeDefined()
  })

  it('pruneExpiredSignals keeps signals without valid_until', () => {
    useStrategyStore.setState({
      pendingSignals: {
        s1: { strategy_id: 's1', instrument: 'NIFTY', direction: 'long' as const },
      },
    })

    useStrategyStore.getState().pruneExpiredSignals()

    expect(useStrategyStore.getState().pendingSignals['s1']).toBeDefined()
  })

  it('handleWsMessage parses string data', () => {
    const signal = JSON.stringify({
      strategy_id: 's1',
      instrument: 'NIFTY',
      direction: 'long',
    })

    useStrategyStore.getState().handleWsMessage('signals:user1', signal)

    expect(useStrategyStore.getState().pendingSignals['s1']).toBeDefined()
  })

  it('handleWsMessage ignores invalid JSON string', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})

    useStrategyStore.getState().handleWsMessage('signals:user1', 'not-json')

    expect(Object.keys(useStrategyStore.getState().pendingSignals)).toHaveLength(0)
    spy.mockRestore()
  })

  it('disconnectWebSocket sets wsConnected to false', () => {
    useStrategyStore.setState({ wsConnected: true })

    useStrategyStore.getState().disconnectWebSocket()

    expect(useStrategyStore.getState().wsConnected).toBe(false)
  })
})

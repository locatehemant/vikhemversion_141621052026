/**
 * StrategyDashboard — lists strategies with activate/deactivate toggle.
 * Shows live signal alerts and trade notifications from the WebSocket.
 * Displays today P&L, total P&L, open positions. Click navigates to detail page.
 */
import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useStrategyStore } from '@/stores/strategyStore'
import { StrategyCreateModal } from './StrategyCreateModal'
import { SignalActionPopup } from './SignalActionPopup'
import type { Strategy } from '@/types'
import api from '@/api/client'
import toast from 'react-hot-toast'

const CRYPTO_SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'BTCUSD', 'ETHUSD', 'SOLUSDT', 'XRPUSDT']

type MarketFilter = 'all' | 'india' | 'crypto'

const classifyStrategy = (s: Strategy): 'india' | 'crypto' => {
  const instruments = (s.config.instruments as string[] | undefined) ?? []
  const primary = (s.config.instrument as string | undefined) ?? ''
  const all = [...instruments, primary].map((i) => i.toUpperCase())
  return all.some((sym) => CRYPTO_SYMBOLS.includes(sym)) ? 'crypto' : 'india'
}

interface StrategySummary {
  id: string
  name: string
  is_active: boolean
  automation_mode: string
  wallet_type: string
  today_pnl: number
  total_pnl: number
  open_positions_count: number
  win_rate: number
}

export const StrategyDashboard: React.FC = () => {
  const { strategies, isLoading, fetch, toggle, remove, pendingSignals, recentTrades, clearPendingSignal } =
    useStrategyStore()
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [togglingId, setTogglingId] = useState<string | null>(null)
  const [summaries, setSummaries] = useState<Record<string, StrategySummary>>({})
  const [signalPopupId, setSignalPopupId] = useState<string | null>(null)
  const [marketFilter, setMarketFilter] = useState<MarketFilter>('all')
  const navigate = useNavigate()

  useEffect(() => { void fetch() }, [fetch])

  // Fetch summaries for P&L data
  useEffect(() => {
    const fetchSummaries = async () => {
      try {
        const { data } = await api.get<StrategySummary[]>('/strategies/summary')
        const map: Record<string, StrategySummary> = {}
        data.forEach((s) => { map[s.id] = s })
        setSummaries(map)
      } catch {
        // Silently fail — summary is optional enhancement
      }
    }
    fetchSummaries()
    const interval = setInterval(fetchSummaries, 15000)
    return () => clearInterval(interval)
  }, [])

  // Derive strategy signal state for blinking dot indicator
  const getSignalState = (s: Strategy): 'trading' | 'signal' | 'analysing' | 'idle' => {
    if (recentTrades[s.id]) return 'trading'
    if (pendingSignals[s.id]) return 'signal'
    if (s.is_active) return 'analysing'
    return 'idle'
  }

  const handleToggle = async (s: Strategy) => {
    setTogglingId(s.id)
    try {
      await toggle(s.id, !s.is_active)
      toast.success(`Strategy ${s.name} ${!s.is_active ? 'activated' : 'deactivated'}`)
    } catch (err) {
      const errMsg = (err as any).response?.data?.detail || (err as any).message || 'Failed to toggle strategy'
      toast.error(`Error: ${errMsg}`)
    } finally {
      setTogglingId(null)
    }
  }

  const handleDelete = async (id: string, name: string) => {
    if (!window.confirm(`Permanently delete strategy "${name}"?`)) return
    try {
      await remove(id)
      toast.success('Strategy deleted')
    } catch (err) {
      const errMsg = (err as any).response?.data?.detail || (err as any).message || 'Failed to delete'
      toast.error(`Error: ${errMsg}`)
    }
  }

  if (isLoading) return <p>Loading strategies…</p>

  const filteredStrategies = strategies.filter((s) => {
    if (marketFilter === 'all') return true
    return classifyStrategy(s) === marketFilter
  })

  const filterTabs: { key: MarketFilter; label: string }[] = [
    { key: 'all', label: 'All' },
    { key: 'india', label: 'India Markets' },
    { key: 'crypto', label: 'Crypto' },
  ]

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
        <h2 style={{ margin: 0 }}>Strategies</h2>
        <button
          onClick={() => setShowCreateModal(true)}
          style={{
            background: '#059669',
            color: '#fff',
            border: 'none',
            borderRadius: 4,
            padding: '8px 16px',
            cursor: 'pointer',
            fontSize: 13,
            fontWeight: 500,
          }}
        >
          + Create Strategy
        </button>
      </div>

      {/* Market filter tabs */}
      <div style={{ display: 'flex', gap: 0, marginBottom: 16, borderBottom: '1px solid #374151' }}>
        {filterTabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setMarketFilter(tab.key)}
            style={{
              background: 'transparent',
              color: marketFilter === tab.key ? '#3b82f6' : '#9ca3af',
              border: 'none',
              borderBottom: marketFilter === tab.key ? '2px solid #3b82f6' : '2px solid transparent',
              padding: '8px 20px',
              cursor: 'pointer',
              fontSize: 13,
              fontWeight: marketFilter === tab.key ? 600 : 400,
              transition: 'all 0.2s',
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {filteredStrategies.length === 0 && <p>No strategies yet. Create one to get started.</p>}
      <table style={{ width: '100%', borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ borderBottom: '1px solid #333', textAlign: 'left' }}>
            <th style={{ padding: 10 }}>Name</th>
            <th>Mode</th>
            <th>Wallet</th>
            <th>Today P&L</th>
            <th>Total P&L</th>
            <th>Open Pos.</th>
            <th>Status</th>
            <th title="🟢 Trading  🟡 Signal  🔵 Analysing  ⚫ Idle">
              Signal{' '}
              <span style={{ fontSize: 10, fontWeight: 400, opacity: 0.7 }}>
                (🟢Trade 🟡Signal 🔵Scan ⚫Idle)
              </span>
            </th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {filteredStrategies.map((s) => {
            const summary = summaries[s.id]
            return (
              <tr
                key={s.id}
                style={{ borderBottom: '1px solid #222', cursor: 'pointer' }}
                onClick={(e) => {
                  if ((e.target as HTMLElement).closest('button, [data-signal-dot]')) return
                  navigate(`/strategies/${s.id}`)
                }}
              >
                <td style={{ padding: 10 }}>{s.name}</td>
                <td>{s.automation_mode}</td>
                <td>{s.wallet_type}</td>
                <td style={{ color: (summary?.today_pnl ?? 0) >= 0 ? '#34d399' : '#f87171', fontSize: 13 }}>
                  {summary ? `₹${summary.today_pnl.toFixed(0)}` : '—'}
                </td>
                <td style={{ color: (summary?.total_pnl ?? 0) >= 0 ? '#34d399' : '#f87171', fontSize: 13 }}>
                  {summary ? `₹${summary.total_pnl.toFixed(0)}` : '—'}
                </td>
                <td style={{ fontSize: 13 }}>
                  {summary ? summary.open_positions_count : '—'}
                </td>
                <td>
                  <span style={{ color: s.is_active ? '#34d399' : '#9ca3af' }}>
                    {s.is_active ? '● Active' : '○ Inactive'}
                  </span>
                </td>
                <td style={{ fontSize: 12, textAlign: 'center', position: 'relative' }}>
                  {(() => {
                    const state = getSignalState(s)
                    const colors: Record<string, string> = {
                      trading: '#22c55e',   // green
                      signal: '#eab308',    // yellow
                      analysing: '#3b82f6', // blue
                      idle: '#6b7280',      // grey
                    }
                    const labels: Record<string, string> = {
                      trading: 'Executing trade',
                      signal: `${pendingSignals[s.id]?.instrument} ${pendingSignals[s.id]?.direction?.toUpperCase()} R:R ${pendingSignals[s.id]?.rr_ratio?.toFixed(1)}`,
                      analysing: 'Scanning market',
                      idle: 'Inactive',
                    }
                    const blink = state !== 'idle'
                    return (
                      <>
                        <span
                          data-signal-dot
                          title={labels[state]}
                          onClick={(e) => {
                            if (state === 'signal') {
                              e.stopPropagation()
                              setSignalPopupId(signalPopupId === s.id ? null : s.id)
                            }
                          }}
                          style={{
                            display: 'inline-block',
                            width: 10,
                            height: 10,
                            borderRadius: '50%',
                            backgroundColor: colors[state],
                            animation: blink ? 'blink 1.2s ease-in-out infinite' : 'none',
                            cursor: state === 'signal' ? 'pointer' : 'default',
                          }}
                        />
                        {state === 'signal' && signalPopupId === s.id && pendingSignals[s.id] && (
                          <SignalActionPopup
                            signal={pendingSignals[s.id]}
                            onClose={() => setSignalPopupId(null)}
                            onApproved={() => { setSignalPopupId(null); clearPendingSignal(s.id); fetch() }}
                            onRejected={() => { setSignalPopupId(null); clearPendingSignal(s.id) }}
                          />
                        )}
                      </>
                    )
                  })()}
                </td>
                <td style={{ display: 'flex', gap: 8, padding: 10 }}>
                  <button
                    onClick={() => handleToggle(s)}
                    disabled={togglingId === s.id}
                    style={{
                      background: s.is_active ? '#7f1d1d' : '#065f46',
                      color: '#fff', border: 'none', borderRadius: 4,
                      padding: '4px 12px', cursor: togglingId === s.id ? 'not-allowed' : 'pointer',
                      opacity: togglingId === s.id ? 0.6 : 1,
                    }}
                  >
                    {s.is_active ? 'Stop' : 'Start'}
                  </button>
                  <button
                    onClick={() => handleDelete(s.id, s.name)}
                    style={{ background: '#374151', color: '#fff', border: 'none', borderRadius: 4, padding: '4px 12px', cursor: 'pointer' }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>

      <StrategyCreateModal
        isOpen={showCreateModal}
        onClose={() => setShowCreateModal(false)}
        onSuccess={() => fetch()}
      />
    </div>
  )
}

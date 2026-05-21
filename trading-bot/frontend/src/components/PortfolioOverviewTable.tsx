/**
 * PortfolioOverviewTable — consolidated view of all portfolios with their strategies, wallets, and instruments.
 * Quick-action buttons for assign/unassign.
 */
import React, { useEffect, useState } from 'react'
import { portfoliosApi, strategiesApi, walletsApi } from '@/api'
import type { Strategy, Wallet } from '@/types'
import toast from 'react-hot-toast'

interface PortfolioSummary {
  id: string
  name: string
  description: string | null
  is_active: boolean
  instruments: string[]
  strategies: Array<{ id: string; name: string; is_active: boolean }>
  wallets: Array<{ id: string; name: string; wallet_type: string; balance: number; currency: string }>
}

interface Props {
  onRefresh?: () => void
}

export const PortfolioOverviewTable: React.FC<Props> = ({ onRefresh }) => {
  const [portfolios, setPortfolios] = useState<PortfolioSummary[]>([])
  const [allStrategies, setAllStrategies] = useState<Strategy[]>([])
  const [allWallets, setAllWallets] = useState<Wallet[]>([])
  const [loading, setLoading] = useState(true)
  const [assignModal, setAssignModal] = useState<{ portfolioId: string; type: 'strategy' | 'wallet' } | null>(null)

  const fetchData = async () => {
    try {
      const [portRes, stratRes, walRes] = await Promise.all([
        portfoliosApi.list(),
        strategiesApi.list(),
        walletsApi.list(),
      ])
      // Fetch detail for each portfolio to get strategies/wallets/instruments
      const details = await Promise.all(
        portRes.data.map(async (p: any) => {
          try {
            const { data: detail } = await portfoliosApi.get(p.id)
            return {
              id: p.id,
              name: p.name,
              description: p.description,
              is_active: p.is_active,
              instruments: detail.instruments || (p as any).instruments || [],
              strategies: detail.strategies?.map((s: any) => ({ id: s.id, name: s.name, is_active: s.is_active })) || [],
              wallets: detail.wallets?.map((w: any) => ({ id: w.id, name: w.name, wallet_type: w.wallet_type, balance: w.balance, currency: w.currency })) || [],
            }
          } catch {
            return { id: p.id, name: p.name, description: p.description, is_active: p.is_active ?? true, instruments: [], strategies: [], wallets: [] }
          }
        })
      )
      setPortfolios(details)
      setAllStrategies(stratRes.data)
      setAllWallets(walRes.data)
    } catch {
      toast.error('Failed to load portfolio overview')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchData() }, [])

  const handleUnassign = async (portfolioId: string, type: 'strategy' | 'wallet', itemId: string) => {
    try {
      const body = type === 'strategy' ? { strategy_ids: [itemId] } : { wallet_ids: [itemId] }
      await portfoliosApi.unassign(portfolioId, body)
      toast.success('Unassigned')
      fetchData()
      onRefresh?.()
    } catch {
      toast.error('Failed to unassign')
    }
  }

  const handleQuickAssign = async (portfolioId: string, type: 'strategy' | 'wallet', itemId: string) => {
    try {
      const body = type === 'strategy' ? { strategy_ids: [itemId] } : { wallet_ids: [itemId] }
      await portfoliosApi.assign(portfolioId, body)
      toast.success('Assigned')
      setAssignModal(null)
      fetchData()
      onRefresh?.()
    } catch {
      toast.error('Failed to assign')
    }
  }

  if (loading) return <div style={{ color: '#9ca3af', fontSize: 13, padding: 16 }}>Loading overview...</div>
  if (portfolios.length === 0) return null

  return (
    <div style={{ background: '#1a1a2e', borderRadius: 8, padding: 20, marginBottom: 24 }}>
      <h3 style={{ margin: '0 0 16px', fontSize: 14 }}>Portfolio Overview</h3>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ color: '#9ca3af', borderBottom: '1px solid #374151' }}>
              <th style={{ padding: '8px 10px', textAlign: 'left' }}>Portfolio</th>
              <th style={{ padding: '8px 10px', textAlign: 'center' }}>Status</th>
              <th style={{ padding: '8px 10px', textAlign: 'left' }}>Strategies</th>
              <th style={{ padding: '8px 10px', textAlign: 'left' }}>Wallets</th>
              <th style={{ padding: '8px 10px', textAlign: 'left' }}>Instruments</th>
              <th style={{ padding: '8px 10px', textAlign: 'center' }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {portfolios.map(p => (
              <tr key={p.id} style={{ borderBottom: '1px solid #1f2937' }}>
                <td style={{ padding: '10px', verticalAlign: 'top' }}>
                  <div style={{ fontWeight: 500, color: '#e5e7eb' }}>{p.name}</div>
                  {p.description && <div style={{ fontSize: 11, color: '#6b7280', marginTop: 2 }}>{p.description}</div>}
                </td>
                <td style={{ padding: '10px', textAlign: 'center', verticalAlign: 'top' }}>
                  <span style={{ color: p.is_active ? '#34d399' : '#6b7280' }}>
                    {p.is_active ? '● Active' : '○ Inactive'}
                  </span>
                </td>
                <td style={{ padding: '10px', verticalAlign: 'top' }}>
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {p.strategies.map(s => (
                      <span key={s.id} style={{
                        background: '#16162a', border: '1px solid #374151', borderRadius: 12,
                        padding: '2px 8px', display: 'inline-flex', alignItems: 'center', gap: 4,
                      }}>
                        <span style={{ color: s.is_active ? '#34d399' : '#6b7280', fontSize: 10 }}>
                          {s.is_active ? '✓' : '✗'}
                        </span>
                        <span style={{ color: '#d1d5db' }}>{s.name}</span>
                        <button
                          onClick={() => handleUnassign(p.id, 'strategy', s.id)}
                          style={{ background: 'none', border: 'none', color: '#6b7280', cursor: 'pointer', fontSize: 12, padding: 0 }}
                          title="Unassign"
                        >×</button>
                      </span>
                    ))}
                    {p.strategies.length === 0 && <span style={{ color: '#6b7280' }}>—</span>}
                  </div>
                </td>
                <td style={{ padding: '10px', verticalAlign: 'top' }}>
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {p.wallets.map(w => (
                      <span key={w.id} style={{
                        background: '#16162a', border: '1px solid #374151', borderRadius: 12,
                        padding: '2px 8px', display: 'inline-flex', alignItems: 'center', gap: 4,
                      }}>
                        <span style={{ color: '#d1d5db' }}>
                          {w.wallet_type === 'paper' ? '📊' : '💰'} ₹{w.balance.toLocaleString()}
                        </span>
                        <button
                          onClick={() => handleUnassign(p.id, 'wallet', w.id)}
                          style={{ background: 'none', border: 'none', color: '#6b7280', cursor: 'pointer', fontSize: 12, padding: 0 }}
                          title="Unassign"
                        >×</button>
                      </span>
                    ))}
                    {p.wallets.length === 0 && <span style={{ color: '#6b7280' }}>—</span>}
                  </div>
                </td>
                <td style={{ padding: '10px', verticalAlign: 'top' }}>
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {p.instruments.map((instr: string) => (
                      <span key={instr} style={{
                        background: '#1e3a5f', borderRadius: 10, padding: '2px 8px', color: '#93c5fd',
                      }}>
                        {instr}
                      </span>
                    ))}
                    {p.instruments.length === 0 && <span style={{ color: '#6b7280' }}>—</span>}
                  </div>
                </td>
                <td style={{ padding: '10px', textAlign: 'center', verticalAlign: 'top' }}>
                  <div style={{ display: 'flex', gap: 4, justifyContent: 'center' }}>
                    <button
                      onClick={() => setAssignModal({ portfolioId: p.id, type: 'strategy' })}
                      style={{ background: '#2d2d4a', color: '#e5e7eb', border: 'none', borderRadius: 4, padding: '3px 8px', cursor: 'pointer', fontSize: 11 }}
                    >+ Strategy</button>
                    <button
                      onClick={() => setAssignModal({ portfolioId: p.id, type: 'wallet' })}
                      style={{ background: '#2d2d4a', color: '#e5e7eb', border: 'none', borderRadius: 4, padding: '3px 8px', cursor: 'pointer', fontSize: 11 }}
                    >+ Wallet</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Quick Assign Modal */}
      {assignModal && (
        <div style={{
          position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
        }} onClick={() => setAssignModal(null)}>
          <div style={{ background: '#1a1a2e', border: '1px solid #2d2d4a', borderRadius: 8, padding: 20, width: 360, maxHeight: '60vh', overflow: 'auto' }}
            onClick={e => e.stopPropagation()}>
            <h4 style={{ margin: '0 0 12px', color: '#e5e7eb' }}>
              Assign {assignModal.type === 'strategy' ? 'Strategy' : 'Wallet'}
            </h4>
            {assignModal.type === 'strategy' ? (
              <>
                {allStrategies
                  .filter(s => !portfolios.find(p => p.id === assignModal.portfolioId)?.strategies.some(ps => ps.id === s.id))
                  .map(s => (
                    <div key={s.id} style={{
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                      padding: '8px 0', borderBottom: '1px solid #1f2937',
                    }}>
                      <span style={{ color: '#d1d5db' }}>{s.name} <span style={{ color: '#6b7280', fontSize: 11 }}>({s.automation_mode})</span></span>
                      <button onClick={() => handleQuickAssign(assignModal.portfolioId, 'strategy', s.id)}
                        style={{ background: '#065f46', color: '#fff', border: 'none', borderRadius: 4, padding: '4px 10px', cursor: 'pointer', fontSize: 11 }}>
                        Assign
                      </button>
                    </div>
                  ))}
                {allStrategies.filter(s => !portfolios.find(p => p.id === assignModal.portfolioId)?.strategies.some(ps => ps.id === s.id)).length === 0 && (
                  <div style={{ color: '#6b7280', fontSize: 12 }}>All strategies are assigned.</div>
                )}
              </>
            ) : (
              <>
                {allWallets
                  .filter(w => !portfolios.find(p => p.id === assignModal.portfolioId)?.wallets.some(pw => pw.id === w.id))
                  .map(w => (
                    <div key={w.id} style={{
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                      padding: '8px 0', borderBottom: '1px solid #1f2937',
                    }}>
                      <span style={{ color: '#d1d5db' }}>{w.name} — {w.wallet_type} ₹{w.balance.toLocaleString()}</span>
                      <button onClick={() => handleQuickAssign(assignModal.portfolioId, 'wallet', w.id)}
                        style={{ background: '#065f46', color: '#fff', border: 'none', borderRadius: 4, padding: '4px 10px', cursor: 'pointer', fontSize: 11 }}>
                        Assign
                      </button>
                    </div>
                  ))}
                {allWallets.filter(w => !portfolios.find(p => p.id === assignModal.portfolioId)?.wallets.some(pw => pw.id === w.id)).length === 0 && (
                  <div style={{ color: '#6b7280', fontSize: 12 }}>All wallets are assigned.</div>
                )}
              </>
            )}
            <button onClick={() => setAssignModal(null)}
              style={{ marginTop: 12, background: '#374151', color: '#e5e7eb', border: 'none', borderRadius: 4, padding: '6px 14px', cursor: 'pointer', fontSize: 12 }}>
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

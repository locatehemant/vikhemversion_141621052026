import React, { useEffect, useState, useCallback } from 'react'
import toast from 'react-hot-toast'
import { PortfolioDashboard } from '@/components/PortfolioDashboard'
import { PortfolioOverviewTable } from '@/components/PortfolioOverviewTable'
import { InstrumentSearch } from '@/components/InstrumentSearch'
import { portfoliosApi, strategiesApi, walletsApi } from '@/api'
import type { Portfolio, PortfolioDetail, Strategy, Wallet } from '@/types'

export const PortfolioPage: React.FC = () => {
  const [portfolios, setPortfolios] = useState<Portfolio[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<PortfolioDetail | null>(null)
  const [strategies, setStrategies] = useState<Strategy[]>([])
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [loading, setLoading] = useState(true)
  const [showCreate, setShowCreate] = useState(false)
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [newInstruments, setNewInstruments] = useState<string[]>([])
  const [showAssign, setShowAssign] = useState(false)
  const [showCreateWallet, setShowCreateWallet] = useState(false)

  const fetchPortfolios = useCallback(async () => {
    try {
      const { data } = await portfoliosApi.list()
      setPortfolios(data)
    } catch { /* ignore */ }
  }, [])

  const fetchDetail = useCallback(async (id: string) => {
    try {
      const { data } = await portfoliosApi.get(id)
      setDetail(data)
    } catch {
      toast.error('Failed to load portfolio details')
    }
  }, [])

  const fetchResources = useCallback(async () => {
    try {
      const [s, w] = await Promise.all([strategiesApi.list(), walletsApi.list()])
      setStrategies(s.data)
      setWallets(w.data)
    } catch { /* ignore */ }
  }, [])

  useEffect(() => {
    setLoading(true)
    Promise.all([fetchPortfolios(), fetchResources()]).finally(() => setLoading(false))
  }, [fetchPortfolios, fetchResources])

  useEffect(() => {
    if (selectedId) fetchDetail(selectedId)
  }, [selectedId, fetchDetail])

  // Auto-select first portfolio
  useEffect(() => {
    if (!selectedId && portfolios.length > 0) setSelectedId(portfolios[0].id)
  }, [portfolios, selectedId])

  const handleCreate = async () => {
    if (!newName.trim()) return
    try {
      const { data } = await portfoliosApi.create({ name: newName.trim(), description: newDesc.trim() || undefined, instruments: newInstruments })
      setPortfolios((p) => [data, ...p])
      setSelectedId(data.id)
      setShowCreate(false)
      setNewName('')
      setNewDesc('')
      setNewInstruments([])
      toast.success('Portfolio created')
    } catch {
      toast.error('Failed to create portfolio')
    }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this portfolio? Strategies and wallets will be unassigned but not deleted.')) return
    try {
      await portfoliosApi.delete(id)
      setPortfolios((p) => p.filter((x) => x.id !== id))
      if (selectedId === id) {
        setSelectedId(null)
        setDetail(null)
      }
      toast.success('Portfolio deleted')
    } catch {
      toast.error('Failed to delete portfolio')
    }
  }

  const handleAssign = async (strategyIds: string[], walletIds: string[]) => {
    if (!selectedId) return
    try {
      await portfoliosApi.assign(selectedId, { strategy_ids: strategyIds, wallet_ids: walletIds })
      await fetchDetail(selectedId)
      setShowAssign(false)
      toast.success('Assigned successfully')
    } catch {
      toast.error('Failed to assign')
    }
  }

  const handleUnassign = async (type: 'strategy' | 'wallet', id: string) => {
    if (!selectedId) return
    try {
      const body = type === 'strategy' ? { strategy_ids: [id] } : { wallet_ids: [id] }
      await portfoliosApi.unassign(selectedId, body)
      await fetchDetail(selectedId)
      toast.success('Unassigned')
    } catch {
      toast.error('Failed to unassign')
    }
  }

  const handleCreateWallet = async (name: string, walletType: 'paper' | 'real', initialBalance: number) => {
    try {
      const { data } = await walletsApi.create({ name, wallet_type: walletType, initial_balance: initialBalance })
      setWallets((w) => [data, ...w])
      setShowCreateWallet(false)
      toast.success('Wallet created')
    } catch {
      toast.error('Failed to create wallet')
    }
  }

  if (loading) return <div style={{ padding: 24, color: '#9ca3af' }}>Loading portfolios…</div>

  const assignedStrategyIds = new Set(detail?.strategies.map((s) => s.id) ?? [])
  const assignedWalletIds = new Set(detail?.wallets.map((w) => w.id) ?? [])
  const unassignedStrategies = strategies.filter((s) => !assignedStrategyIds.has(s.id))
  const unassignedWallets = wallets.filter((w) => !assignedWalletIds.has(w.id))

  return (
    <div style={{ display: 'flex', gap: 24 }}>
      {/* Sidebar — Portfolio List */}
      <div style={{ width: 260, flexShrink: 0 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <h2 style={{ margin: 0 }}>Portfolios</h2>
          <button onClick={() => setShowCreate(true)} style={btnStyle}>+ New</button>
        </div>

        {showCreate && (
          <div style={cardStyle}>
            <input placeholder="Portfolio name" value={newName} onChange={(e) => setNewName(e.target.value)}
              style={inputStyle} autoFocus />
            <input placeholder="Description (optional)" value={newDesc} onChange={(e) => setNewDesc(e.target.value)}
              style={{ ...inputStyle, marginTop: 8 }} />
            <div style={{ marginTop: 8 }}>
              <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Instruments</label>
              <InstrumentSearch selected={newInstruments} onChange={setNewInstruments} placeholder="Search to add instruments..." />
            </div>
            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
              <button onClick={handleCreate} style={{ ...btnStyle, background: '#2563eb' }}>Create</button>
              <button onClick={() => setShowCreate(false)} style={btnStyle}>Cancel</button>
            </div>
          </div>
        )}

        {portfolios.length === 0 && !showCreate && (
          <div style={{ color: '#6b7280', fontSize: 14 }}>No portfolios yet. Create one to get started.</div>
        )}

        {portfolios.map((p) => (
          <div key={p.id} onClick={() => setSelectedId(p.id)} style={{
            ...cardStyle,
            cursor: 'pointer',
            borderColor: selectedId === p.id ? '#2563eb' : '#2d2d4a',
            marginBottom: 8,
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <div style={{ fontWeight: 600 }}>{p.name}</div>
                {p.description && <div style={{ fontSize: 12, color: '#9ca3af', marginTop: 2 }}>{p.description}</div>}
              </div>
              <button onClick={(e) => { e.stopPropagation(); handleDelete(p.id) }}
                style={{ ...btnStyle, color: '#f87171', padding: '2px 6px', fontSize: 12 }}>✕</button>
            </div>
          </div>
        ))}
      </div>

      {/* Main Content */}
      <div style={{ flex: 1 }}>
        {/* Overview Table */}
        <PortfolioOverviewTable onRefresh={() => { fetchPortfolios(); if (selectedId) fetchDetail(selectedId) }} />

        {!detail ? (
          <div style={{ color: '#6b7280', padding: 40, textAlign: 'center' }}>
            {portfolios.length === 0 ? 'Create a portfolio to start tracking strategy performance.' : 'Select a portfolio from the sidebar.'}
          </div>
        ) : (
          <>
            {/* Performance Dashboard */}
            {detail.performance && detail.performance.total_trades > 0 ? (
              <PortfolioDashboard
                pnlData={detail.performance.daily_pnl}
                totalPnl={detail.performance.total_pnl}
                winRate={detail.performance.win_rate}
                maxDrawdown={detail.performance.max_drawdown}
                strategyPerformance={detail.performance.strategy_performance || []}
                wallets={detail.wallets}
              />
            ) : (
              <div style={{ ...cardStyle, marginBottom: 24, textAlign: 'center', color: '#6b7280' }}>
                <h3 style={{ margin: '0 0 8px' }}>Performance</h3>
                No closed trades yet. Performance metrics will appear once strategies execute trades.
              </div>
            )}

            {/* Assigned Strategies */}
            <div style={{ ...cardStyle, marginBottom: 16 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3 style={{ margin: 0 }}>Strategies ({detail.strategies.length})</h3>
                <button onClick={() => setShowAssign(true)} style={btnStyle}>+ Assign</button>
              </div>
              {detail.strategies.length === 0 && <div style={{ color: '#6b7280', fontSize: 14 }}>No strategies assigned</div>}
              {detail.strategies.map((s) => (
                <div key={s.id} style={{
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  padding: '8px 12px', background: '#16162a', borderRadius: 6, marginBottom: 6,
                }}>
                  <div>
                    <span style={{ fontWeight: 500 }}>{s.name}</span>
                    <span style={{ fontSize: 12, color: '#9ca3af', marginLeft: 8 }}>
                      {s.automation_mode} · {s.broker_type} · {s.wallet_type}
                    </span>
                    {s.is_active && <span style={{ color: '#34d399', marginLeft: 8, fontSize: 12 }}>● Running</span>}
                  </div>
                  <button onClick={() => handleUnassign('strategy', s.id)}
                    style={{ ...btnStyle, fontSize: 11, padding: '2px 8px' }}>Remove</button>
                </div>
              ))}
            </div>

            {/* Assigned Wallets */}
            <div style={cardStyle}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3 style={{ margin: 0 }}>Wallets ({detail.wallets.length})</h3>
                <button onClick={() => setShowCreateWallet(true)} style={btnStyle}>+ Create Wallet</button>
              </div>
              {detail.wallets.length === 0 && <div style={{ color: '#6b7280', fontSize: 14 }}>No wallets assigned</div>}
              {detail.wallets.map((w) => (
                <div key={w.id} style={{
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  padding: '8px 12px', background: '#16162a', borderRadius: 6, marginBottom: 6,
                }}>
                  <div>
                    <span style={{ fontWeight: 500 }}>
                      {w.wallet_type === 'paper' ? '📊' : '💰'} {w.name}
                    </span>
                    <span style={{ fontSize: 12, color: '#9ca3af', marginLeft: 8 }}>
                      {w.wallet_type} · {w.currency} · Balance: ₹{w.balance.toLocaleString()}
                    </span>
                  </div>
                  <button onClick={() => handleUnassign('wallet', w.id)}
                    style={{ ...btnStyle, fontSize: 11, padding: '2px 8px' }}>Remove</button>
                </div>
              ))}
            </div>

            {/* Assign Modal */}
            {showAssign && (
              <AssignModal
                strategies={unassignedStrategies}
                wallets={unassignedWallets}
                onAssign={handleAssign}
                onClose={() => setShowAssign(false)}
              />
            )}

            {/* Create Wallet Modal */}
            {showCreateWallet && (
              <CreateWalletModal
                onCreate={handleCreateWallet}
                onClose={() => setShowCreateWallet(false)}
              />
            )}
          </>
        )}
      </div>
    </div>
  )
}

/* ── Assign Modal ─────────────────────────────────────────────────── */
const AssignModal: React.FC<{
  strategies: Strategy[]
  wallets: Wallet[]
  onAssign: (strategyIds: string[], walletIds: string[]) => void
  onClose: () => void
}> = ({ strategies, wallets, onAssign, onClose }) => {
  const [selStrategies, setSelStrategies] = useState<Set<string>>(new Set())
  const [selWallets, setSelWallets] = useState<Set<string>>(new Set())

  const toggleStrategy = (id: string) => {
    setSelStrategies((prev) => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }
  const toggleWallet = (id: string) => {
    setSelWallets((prev) => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
    }} onClick={onClose}>
      <div style={{ ...cardStyle, width: 480, maxHeight: '70vh', overflow: 'auto' }}
        onClick={(e) => e.stopPropagation()}>
        <h3 style={{ margin: '0 0 16px' }}>Assign to Portfolio</h3>

        {strategies.length > 0 && (
          <>
            <h4 style={{ margin: '0 0 8px', color: '#60a5fa' }}>Strategies</h4>
            {strategies.map((s) => (
              <label key={s.id} style={{
                display: 'flex', alignItems: 'center', gap: 8, padding: '6px 0', cursor: 'pointer',
              }}>
                <input type="checkbox" checked={selStrategies.has(s.id)} onChange={() => toggleStrategy(s.id)} />
                <span>{s.name}</span>
                <span style={{ fontSize: 12, color: '#9ca3af' }}>({s.automation_mode} · {s.broker_type})</span>
              </label>
            ))}
          </>
        )}

        {wallets.length > 0 && (
          <>
            <h4 style={{ margin: '12px 0 8px', color: '#60a5fa' }}>Wallets</h4>
            {wallets.map((w) => (
              <label key={w.id} style={{
                display: 'flex', alignItems: 'center', gap: 8, padding: '6px 0', cursor: 'pointer',
              }}>
                <input type="checkbox" checked={selWallets.has(w.id)} onChange={() => toggleWallet(w.id)} />
                <span>{w.name} — {w.wallet_type} · {w.currency} ₹{w.balance.toLocaleString()}</span>
              </label>
            ))}
          </>
        )}

        {strategies.length === 0 && wallets.length === 0 && (
          <div style={{ color: '#6b7280' }}>All strategies and wallets are already assigned.</div>
        )}

        <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
          <button onClick={() => onAssign([...selStrategies], [...selWallets])}
            disabled={selStrategies.size === 0 && selWallets.size === 0}
            style={{ ...btnStyle, background: '#2563eb', opacity: (selStrategies.size === 0 && selWallets.size === 0) ? 0.5 : 1 }}>
            Assign Selected
          </button>
          <button onClick={onClose} style={btnStyle}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

/* ── Create Wallet Modal ───────────────────────────────────────────── */
const CreateWalletModal: React.FC<{
  onCreate: (name: string, walletType: 'paper' | 'real', initialBalance: number) => void
  onClose: () => void
}> = ({ onCreate, onClose }) => {
  const [name, setName] = useState('')
  const [walletType, setWalletType] = useState<'paper' | 'real'>('paper')
  const [initialBalance, setInitialBalance] = useState(100000)

  const handleSubmit = () => {
    const walletName = name.trim() || `${walletType === 'paper' ? 'Paper' : 'Real'} Wallet`
    onCreate(walletName, walletType, initialBalance)
  }

  return (
    <div style={{
      position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
    }} onClick={onClose}>
      <div style={{ ...cardStyle, width: 400 }} onClick={(e) => e.stopPropagation()}>
        <h3 style={{ margin: '0 0 16px' }}>Create Wallet</h3>

        <div style={{ marginBottom: 12 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: 14 }}>Wallet Name</label>
          <input type="text" value={name} onChange={(e) => setName(e.target.value)}
            placeholder="e.g. My Paper Wallet" maxLength={100}
            style={inputStyle} />
        </div>

        <div style={{ marginBottom: 12 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: 14 }}>Wallet Type</label>
          <select value={walletType} onChange={(e) => setWalletType(e.target.value as 'paper' | 'real')}
            style={inputStyle}>
            <option value="paper">📊 Paper Trading (Simulated)</option>
            <option value="real">💰 Real Trading (Live)</option>
          </select>
        </div>

        <div style={{ marginBottom: 16 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: 14 }}>Initial Balance (INR)</label>
          <input type="number" value={initialBalance} onChange={(e) => setInitialBalance(Number(e.target.value))}
            style={inputStyle} min="0" step="1000" />
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={handleSubmit} style={{ ...btnStyle, background: '#2563eb' }}>Create</button>
          <button onClick={onClose} style={btnStyle}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

/* ── Shared styles ────────────────────────────────────────────────── */
const cardStyle: React.CSSProperties = {
  background: '#1a1a2e', border: '1px solid #2d2d4a', borderRadius: 8, padding: 16,
}
const btnStyle: React.CSSProperties = {
  background: '#2d2d4a', color: '#e5e7eb', border: 'none', borderRadius: 4,
  padding: '6px 12px', cursor: 'pointer', fontSize: 13,
}
const inputStyle: React.CSSProperties = {
  width: '100%', background: '#16162a', border: '1px solid #374151',
  borderRadius: 4, padding: '8px 10px', color: '#e5e7eb', fontSize: 14,
  boxSizing: 'border-box',
}

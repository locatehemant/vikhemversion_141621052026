/**
 * WalletManager — manage user wallets (create, view, update)
 * Displays all wallets with current balance and allows creating new wallets
 */
import React, { useEffect, useState } from 'react'
import type { Wallet, Portfolio } from '@/types'
import { walletsApi, portfoliosApi } from '@/api'
import toast from 'react-hot-toast'

interface WalletManagerProps {
  onWalletCreated?: () => void
}

export const WalletManager: React.FC<WalletManagerProps> = ({ onWalletCreated }) => {
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [portfolios, setPortfolios] = useState<Portfolio[]>([])
  const [editingBalanceId, setEditingBalanceId] = useState<string | null>(null)
  const [editBalanceValue, setEditBalanceValue] = useState('')
  const [newWallet, setNewWallet] = useState<{
    name: string
    wallet_type: 'paper' | 'real'
    currency: string
    initial_balance: number
  }>({
    name: '',
    wallet_type: 'paper',
    currency: 'INR',
    initial_balance: 100000,
  })

  useEffect(() => {
    fetchWallets()
    portfoliosApi.list().then(r => setPortfolios(r.data)).catch(() => {})
  }, [])

  const fetchWallets = async () => {
    try {
      setIsLoading(true)
      const response = await walletsApi.list()
      setWallets(response.data)
    } catch (error) {
      console.error('Failed to fetch wallets:', error)
      toast.error('Failed to load wallets')
    } finally {
      setIsLoading(false)
    }
  }

  const handleCreateWallet = async () => {
    if (newWallet.initial_balance <= 0) {
      toast.error('Initial balance must be greater than 0')
      return
    }

    try {
      await walletsApi.create({
        name: newWallet.name || undefined,
        wallet_type: newWallet.wallet_type,
        currency: newWallet.currency,
        initial_balance: newWallet.initial_balance,
      })
      toast.success(`${newWallet.wallet_type} wallet created successfully!`)
      setNewWallet({ name: '', wallet_type: 'paper', currency: 'INR', initial_balance: 100000 })
      setShowCreateForm(false)
      await fetchWallets()
      onWalletCreated?.()
    } catch (error) {
      console.error('Failed to create wallet:', error)
      toast.error('Failed to create wallet')
    }
  }

  const handleDeleteWallet = async (id: string) => {
    if (!confirm('Are you sure you want to delete this wallet?')) return

    try {
      await walletsApi.delete(id)
      toast.success('Wallet deleted')
      await fetchWallets()
    } catch (error) {
      console.error('Failed to delete wallet:', error)
      toast.error('Failed to delete wallet')
    }
  }

  const handleSaveBalance = async (id: string) => {
    const val = parseFloat(editBalanceValue)
    if (isNaN(val) || val < 0) {
      toast.error('Invalid balance value')
      return
    }
    try {
      await walletsApi.update(id, { balance: val })
      toast.success('Balance updated')
      setEditingBalanceId(null)
      await fetchWallets()
    } catch (error) {
      toast.error('Failed to update balance')
    }
  }

  const getPortfolioName = (pid: string | null) => {
    if (!pid) return '—'
    const p = portfolios.find(x => x.id === pid)
    return p?.name || pid.slice(0, 8)
  }

  return (
    <div style={{ padding: 16, maxWidth: 800, margin: '0 auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <h2 style={{ margin: 0, fontSize: 20 }}>Wallets</h2>
        <button
          onClick={() => setShowCreateForm(!showCreateForm)}
          style={{
            background: '#065f46',
            color: '#fff',
            border: 'none',
            borderRadius: 4,
            padding: '8px 16px',
            cursor: 'pointer',
            fontSize: 13,
          }}
        >
          {showCreateForm ? '✕ Cancel' : '+ Create Wallet'}
        </button>
      </div>

      {showCreateForm && (
        <div style={{ background: '#f5f5f5', padding: 16, borderRadius: 4, marginBottom: 24 }}>
          <h3 style={{ margin: '0 0 12px 0', fontSize: 14 }}>Create New Wallet</h3>

          <div style={{ marginBottom: 12 }}>
            <label style={{ display: 'block', fontSize: 12, marginBottom: 4, fontWeight: 500 }}>
              Wallet Name
            </label>
            <input
              type="text"
              value={newWallet.name}
              onChange={(e) => setNewWallet((prev) => ({ ...prev, name: e.target.value }))}
              placeholder="e.g. NIFTY Scalping Wallet"
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: 4,
                border: '1px solid #ddd',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
              maxLength={100}
            />
          </div>

          <div style={{ marginBottom: 12 }}>
            <label style={{ display: 'block', fontSize: 12, marginBottom: 4, fontWeight: 500 }}>
              Wallet Type
            </label>
            <select
              value={newWallet.wallet_type}
              onChange={(e) => setNewWallet((prev) => ({ ...prev, wallet_type: e.target.value as 'paper' | 'real' }))}
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: 4,
                border: '1px solid #ddd',
                fontSize: 13,
              }}
            >
              <option value="paper">Paper (Practice)</option>
              <option value="real">Real (Live Trading)</option>
            </select>
          </div>

          <div style={{ marginBottom: 12 }}>
            <label style={{ display: 'block', fontSize: 12, marginBottom: 4, fontWeight: 500 }}>
              Currency
            </label>
            <input
              type="text"
              value={newWallet.currency}
              onChange={(e) => setNewWallet((prev) => ({ ...prev, currency: e.target.value.toUpperCase() }))}
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: 4,
                border: '1px solid #ddd',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
              maxLength={10}
            />
          </div>

          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', fontSize: 12, marginBottom: 4, fontWeight: 500 }}>
              Initial Balance
            </label>
            <input
              type="number"
              value={newWallet.initial_balance}
              onChange={(e) => setNewWallet((prev) => ({ ...prev, initial_balance: Number(e.target.value) }))}
              style={{
                width: '100%',
                padding: '8px 12px',
                borderRadius: 4,
                border: '1px solid #ddd',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
              min="0"
              step="1"
            />
          </div>

          <button
            onClick={handleCreateWallet}
            style={{
              background: '#0ea5e9',
              color: '#fff',
              border: 'none',
              borderRadius: 4,
              padding: '8px 16px',
              cursor: 'pointer',
              fontSize: 13,
              fontWeight: 500,
            }}
          >
            Create Wallet
          </button>
        </div>
      )}

      {isLoading ? (
        <div style={{ color: '#999' }}>Loading wallets...</div>
      ) : wallets.length === 0 ? (
        <div style={{ color: '#999' }}>No wallets yet. Create one to get started.</div>
      ) : (
        <table
          style={{
            width: '100%',
            borderCollapse: 'collapse',
            border: '1px solid #ddd',
            borderRadius: 4,
            overflow: 'hidden',
          }}
        >
          <thead style={{ background: '#f5f5f5' }}>
            <tr>
              <th style={{ padding: 10, textAlign: 'left', fontSize: 12, fontWeight: 600 }}>Name</th>
              <th style={{ padding: 10, textAlign: 'left', fontSize: 12, fontWeight: 600 }}>Type</th>
              <th style={{ padding: 10, textAlign: 'left', fontSize: 12, fontWeight: 600 }}>Currency</th>
              <th style={{ padding: 10, textAlign: 'left', fontSize: 12, fontWeight: 600 }}>Portfolio</th>
              <th style={{ padding: 10, textAlign: 'right', fontSize: 12, fontWeight: 600 }}>Balance</th>
              <th style={{ padding: 10, textAlign: 'right', fontSize: 12, fontWeight: 600 }}>Initial</th>
              <th style={{ padding: 10, textAlign: 'center', fontSize: 12, fontWeight: 600 }}>Action</th>
            </tr>
          </thead>
          <tbody>
            {wallets.map((wallet) => (
              <tr key={wallet.id} style={{ borderTop: '1px solid #ddd' }}>
                <td style={{ padding: 10, fontSize: 13, fontWeight: 500 }}>{wallet.name}</td>
                <td style={{ padding: 10 }}>
                  <span
                    style={{
                      display: 'inline-block',
                      padding: '2px 8px',
                      borderRadius: 3,
                      fontSize: 11,
                      fontWeight: 600,
                      background: wallet.wallet_type === 'paper' ? '#e0f2fe' : '#fef3c7',
                      color: wallet.wallet_type === 'paper' ? '#0369a1' : '#92400e',
                    }}
                  >
                    {wallet.wallet_type}
                  </span>
                </td>
                <td style={{ padding: 10 }}>{wallet.currency}</td>
                <td style={{ padding: 10, fontSize: 12, color: '#666' }}>{getPortfolioName(wallet.portfolio_id)}</td>
                <td style={{ padding: 10, textAlign: 'right', fontWeight: 500 }}>
                  {editingBalanceId === wallet.id ? (
                    <span style={{ display: 'inline-flex', gap: 4, alignItems: 'center' }}>
                      <input
                        type="number"
                        value={editBalanceValue}
                        onChange={(e) => setEditBalanceValue(e.target.value)}
                        onKeyDown={(e) => { if (e.key === 'Enter') handleSaveBalance(wallet.id); if (e.key === 'Escape') setEditingBalanceId(null) }}
                        style={{ width: 100, padding: '2px 6px', fontSize: 12, borderRadius: 3, border: '1px solid #ddd' }}
                        autoFocus
                      />
                      <button onClick={() => handleSaveBalance(wallet.id)} style={{ background: '#065f46', color: '#fff', border: 'none', borderRadius: 3, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>✓</button>
                      <button onClick={() => setEditingBalanceId(null)} style={{ background: '#374151', color: '#fff', border: 'none', borderRadius: 3, padding: '2px 8px', cursor: 'pointer', fontSize: 11 }}>✕</button>
                    </span>
                  ) : (
                    <span
                      onClick={() => { setEditingBalanceId(wallet.id); setEditBalanceValue(String(wallet.balance)) }}
                      style={{ cursor: 'pointer', borderBottom: '1px dashed #999' }}
                      title="Click to edit"
                    >
                      {Number(wallet.balance).toFixed(2)}
                    </span>
                  )}
                </td>
                <td style={{ padding: 10, textAlign: 'right', color: '#666', fontSize: 13 }}>
                  {Number(wallet.initial_balance).toFixed(2)}
                </td>
                <td style={{ padding: 10, textAlign: 'center' }}>
                  <button
                    onClick={() => handleDeleteWallet(wallet.id)}
                    style={{
                      background: '#374151',
                      color: '#fff',
                      border: 'none',
                      borderRadius: 3,
                      padding: '4px 12px',
                      cursor: 'pointer',
                      fontSize: 11,
                      fontWeight: 600,
                    }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

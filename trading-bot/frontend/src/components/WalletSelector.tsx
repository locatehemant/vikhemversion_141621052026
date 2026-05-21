/**
 * WalletSelector — displays user's wallets with current balance and type
 * Allows selection of a wallet for strategy operations
 */
import React, { useEffect, useState } from 'react'
import type { Wallet } from '@/types'
import { walletsApi } from '@/api'
import toast from 'react-hot-toast'

interface WalletSelectorProps {
  walletType: 'paper' | 'real'
  onSelectWallet: (wallet: Wallet) => void
  selectedWalletId?: string
}

export const WalletSelector: React.FC<WalletSelectorProps> = ({
  walletType,
  onSelectWallet,
  selectedWalletId,
}) => {
  const [wallets, setWallets] = useState<Wallet[]>([])
  const [isLoading, setIsLoading] = useState(false)

  useEffect(() => {
    const fetchWallets = async () => {
      try {
        setIsLoading(true)
        const response = await walletsApi.list()
        const filtered = response.data.filter((w) => w.wallet_type === walletType)
        setWallets(filtered)

        if (filtered.length > 0 && !selectedWalletId) {
          onSelectWallet(filtered[0])
        }
      } catch (error) {
        console.error('Failed to fetch wallets:', error)
        toast.error('Failed to load wallets')
      } finally {
        setIsLoading(false)
      }
    }

    fetchWallets()
  }, [walletType, selectedWalletId, onSelectWallet])

  if (isLoading) {
    return <div style={{ padding: 10, color: '#999' }}>Loading wallets...</div>
  }

  if (wallets.length === 0) {
    return (
      <div style={{ padding: 10, color: '#d32f2f', fontSize: 12 }}>
        No {walletType} wallets available. Please create one first.
      </div>
    )
  }

  return (
    <div style={{ marginBottom: 16 }}>
      <label style={{ display: 'block', marginBottom: 8, fontSize: 13, fontWeight: 500 }}>
        Select Wallet
      </label>
      <select
        value={selectedWalletId || (wallets[0]?.id ?? '')}
        onChange={(e) => {
          const wallet = wallets.find((w) => w.id === e.target.value)
          if (wallet) onSelectWallet(wallet)
        }}
        style={{
          width: '100%',
          padding: '8px 12px',
          borderRadius: 4,
          border: '1px solid #ddd',
          fontSize: 13,
          fontFamily: 'system-ui',
        }}
      >
        {wallets.map((w) => (
          <option key={w.id} value={w.id}>
            {w.currency} {Number(w.balance).toFixed(2)} (Initial: {Number(w.initial_balance).toFixed(2)})
          </option>
        ))}
      </select>
      <div style={{ fontSize: 11, color: '#999', marginTop: 4 }}>
        {wallets.length} wallet{wallets.length !== 1 ? 's' : ''} available
      </div>
    </div>
  )
}

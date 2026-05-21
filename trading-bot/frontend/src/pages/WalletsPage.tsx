import React from 'react'
import { WalletManager } from '@/components/WalletManager'

export const WalletsPage: React.FC = () => {
  return (
    <div>
      <h2 style={{ marginTop: 0, marginBottom: 20, fontSize: 20 }}>Wallets</h2>
      <WalletManager />
    </div>
  )
}

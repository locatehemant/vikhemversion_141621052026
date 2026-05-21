import React, { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { Toaster } from 'react-hot-toast'
import { useAuthStore } from '@/stores/authStore'
import { LoginPage } from '@/pages/LoginPage'
import { ProtectedRoute } from '@/pages/ProtectedRoute'
import { DashboardPage } from '@/pages/DashboardPage'
import { StrategyDetailPage } from '@/pages/StrategyDetailPage'
import { PortfolioPage } from '@/pages/PortfolioPage'
import { OptionsPage } from '@/pages/OptionsPage'
import { CryptoPage } from '@/pages/CryptoPage'
import { AdminPage } from '@/pages/AdminPage'
import { DataSourcesPage } from '@/pages/DataSourcesPage'
import { WalletsPage } from '@/pages/WalletsPage'
import { ScreenerPage } from '@/pages/ScreenerPage'

const App: React.FC = () => {
  const { isAuthenticated, fetchMe } = useAuthStore()

  useEffect(() => {
    if (isAuthenticated) void fetchMe()
  }, [isAuthenticated, fetchMe])

  return (
    <BrowserRouter>
      <Toaster
        position="top-right"
        toastOptions={{
          style: { background: '#1a1a2e', color: '#e5e7eb', border: '1px solid #374151' },
        }}
      />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route element={<ProtectedRoute />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/strategies" element={<DashboardPage />} />
          <Route path="/strategies/:id" element={<StrategyDetailPage />} />
          <Route path="/portfolio" element={<PortfolioPage />} />
          <Route path="/options" element={<OptionsPage />} />
          <Route path="/crypto" element={<CryptoPage />} />
          <Route path="/screener" element={<ScreenerPage />} />
          <Route path="/data-sources" element={<DataSourcesPage />} />
          <Route path="/wallets" element={<WalletsPage />} />
          <Route path="/admin" element={<AdminPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App

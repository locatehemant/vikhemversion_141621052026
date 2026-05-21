/**
 * KiteLoginButton — shows Kite connection status and provides login action.
 * Checks GET /api/auth/kite/status for connection state.
 */
import React, { useEffect, useState } from 'react'
import api from '@/api/client'

interface KiteStatus {
  connected: boolean
  expires_in_seconds: number
}

export const KiteLoginButton: React.FC = () => {
  const [status, setStatus] = useState<KiteStatus | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  const fetchStatus = async () => {
    try {
      const { data } = await api.get<KiteStatus>('/auth/kite/status')
      setStatus(data)
    } catch {
      setStatus(null)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    fetchStatus()
    const interval = setInterval(fetchStatus, 60000) // Check every minute
    return () => clearInterval(interval)
  }, [])

  const handleLogin = async () => {
    try {
      const { data } = await api.get<{ login_url: string }>('/auth/kite/login-url')
      window.open(data.login_url, '_blank', 'width=800,height=600')
    } catch {
      // Kite not configured
    }
  }

  if (isLoading) return null

  const hoursLeft = status?.connected
    ? Math.round((status.expires_in_seconds || 0) / 3600)
    : 0

  return (
    <div style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: 8,
      padding: '6px 12px',
      background: '#1a1a2e',
      borderRadius: 6,
      fontSize: 13,
    }}>
      {status?.connected ? (
        <>
          <span style={{ color: '#34d399' }}>●</span>
          <span style={{ color: '#e5e7eb' }}>Kite Connected ({hoursLeft}h left)</span>
        </>
      ) : (
        <>
          <span style={{ color: '#f87171' }}>●</span>
          <span style={{ color: '#9ca3af' }}>Kite Disconnected</span>
          <button
            onClick={handleLogin}
            style={{
              background: '#3b82f6',
              color: '#fff',
              border: 'none',
              borderRadius: 4,
              padding: '3px 10px',
              cursor: 'pointer',
              fontSize: 12,
            }}
          >
            Login
          </button>
        </>
      )}
    </div>
  )
}

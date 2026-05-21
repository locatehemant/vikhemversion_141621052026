/**
 * StrategyAlertBanner — displays real-time strategy alerts from WebSocket.
 * Shows data source failures, insufficient balance, missing broker tokens, circuit breaker triggers.
 */
import React from 'react'
import { useStrategyStore } from '@/stores/strategyStore'

const severityStyles: Record<string, { bg: string; border: string; color: string; icon: string }> = {
  error: { bg: '#7f1d1d', border: '#dc2626', color: '#fca5a5', icon: '🚨' },
  warning: { bg: '#78350f', border: '#d97706', color: '#fde68a', icon: '⚠️' },
  info: { bg: '#1e3a5f', border: '#3b82f6', color: '#93c5fd', icon: 'ℹ️' },
}

export const StrategyAlertBanner: React.FC = () => {
  const alerts = useStrategyStore((s) => s.strategyAlerts)
  const strategies = useStrategyStore((s) => s.strategies)
  const clearAlert = useStrategyStore((s) => s.clearAlert)

  const alertEntries = Object.entries(alerts)
  if (alertEntries.length === 0) return null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {alertEntries.map(([strategyId, alert]) => {
        const style = severityStyles[alert.severity] || severityStyles.warning
        const strategyName = strategies.find((s) => s.id === strategyId)?.name || strategyId.slice(0, 8)

        return (
          <div
            key={strategyId}
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '10px 16px',
              background: style.bg,
              border: `1px solid ${style.border}`,
              borderRadius: 8,
              fontSize: 12,
              color: style.color,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 16 }}>{style.icon}</span>
              <div>
                <span style={{ fontWeight: 600 }}>{strategyName}:</span>{' '}
                {alert.message}
              </div>
            </div>
            <button
              onClick={() => clearAlert(strategyId)}
              style={{
                background: 'none',
                border: 'none',
                color: style.color,
                cursor: 'pointer',
                fontSize: 14,
                padding: '0 4px',
                opacity: 0.7,
              }}
              title="Dismiss"
            >
              ✕
            </button>
          </div>
        )
      })}
    </div>
  )
}

/**
 * StrategyCreateModal — form for creating new strategies with full configuration.
 * Supports automation modes, wallet types, and position sizing methods.
 */
import React, { useState } from 'react'
import { strategiesApi } from '@/api'
import toast from 'react-hot-toast'
import { StrategyConfigEditor } from './StrategyConfigEditor'
import { StrategyTemplates } from './StrategyTemplates'

interface StrategyCreateModalProps {
  isOpen: boolean
  onClose: () => void
  onSuccess: () => void
}

export const StrategyCreateModal: React.FC<StrategyCreateModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
}) => {
  const [formData, setFormData] = useState<{
    name: string
    automation_mode: 'auto' | 'semi_auto' | 'manual'
    wallet_type: 'paper' | 'real'
    position_sizing_method: 'fixed' | 'kelly' | 'half_kelly'
    broker_type: 'auto' | 'kite' | 'delta'
    config: Record<string, unknown>
  }>({
    name: '',
    automation_mode: 'semi_auto',
    wallet_type: 'paper',
    position_sizing_method: 'half_kelly',
    broker_type: 'auto',
    config: {},
  })

  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleInputChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>
  ) => {
    const { name, value } = e.target
    setFormData((prev) => ({ ...prev, [name]: value }))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formData.name.trim()) {
      toast.error('Strategy name is required')
      return
    }

    try {
      setIsSubmitting(true)
      const config = formData.config
      const payload = {
        name: formData.name,
        config,
        automation_mode: formData.automation_mode,
        wallet_type: formData.wallet_type,
        position_sizing_method: formData.position_sizing_method,
        broker_type: formData.broker_type,
      }

      await strategiesApi.create(payload as any)
      toast.success('Strategy created successfully!')
      setFormData({
        name: '',
        automation_mode: 'semi_auto',
        wallet_type: 'paper',
        position_sizing_method: 'half_kelly',
        broker_type: 'auto',
        config: {},
      })
      onSuccess()
      onClose()
    } catch (err) {
      const errMsg = (err as any).response?.data?.detail || (err as any).message || 'Failed to create strategy'
      toast.error(errMsg)
    } finally {
      setIsSubmitting(false)
    }
  }

  if (!isOpen) return null

  return (
    <div
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        background: 'rgba(0,0,0,0.7)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: '#111',
          border: '1px solid #333',
          borderRadius: 8,
          padding: 24,
          width: '90%',
          maxWidth: 700,
          maxHeight: '90vh',
          overflowY: 'auto',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 style={{ marginTop: 0, marginBottom: 20 }}>Create Strategy</h2>
        <form onSubmit={handleSubmit}>
          {/* Strategy Name */}
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Strategy Name *
            </label>
            <input
              type="text"
              name="name"
              value={formData.name}
              onChange={handleInputChange}
              placeholder="e.g., Nifty EMA Cross"
              style={{
                width: '100%',
                padding: 10,
                borderRadius: 4,
                border: '1px solid #444',
                background: '#0a0a0a',
                color: '#fff',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
            />
          </div>

          {/* Automation Mode */}
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Automation Mode
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
              {([
                { mode: 'auto', label: '🤖 Automatic', desc: 'Fully automated execution' },
                { mode: 'semi_auto', label: '⚡ Semi-Auto', desc: 'Signals require approval' },
                { mode: 'manual', label: '🎯 Manual', desc: 'Enter trades yourself' },
              ] as const).map((card) => {
                const isSelected = formData.automation_mode === card.mode
                return (
                  <div
                    key={card.mode}
                    onClick={() =>
                      setFormData((prev) => ({
                        ...prev,
                        automation_mode: card.mode as typeof prev.automation_mode,
                      }))
                    }
                    style={{
                      padding: 14,
                      borderRadius: 6,
                      border: isSelected ? '2px solid #10b981' : '1px solid #333',
                      background: isSelected ? '#064e3b' : '#0a0a0a',
                      cursor: 'pointer',
                      textAlign: 'center',
                    }}
                  >
                    <div style={{ fontSize: 15, fontWeight: 600, color: '#fff' }}>{card.label}</div>
                    <div style={{ fontSize: 11, color: '#999', marginTop: 4 }}>{card.desc}</div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Wallet Type */}
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Wallet Type
            </label>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              {([
                { wallet: 'paper', label: '📝 Paper', desc: 'Practice with virtual money' },
                { wallet: 'real', label: '💰 Real', desc: 'Trade with real capital' },
              ] as const).map((card) => {
                const isSelected = formData.wallet_type === card.wallet
                return (
                  <div
                    key={card.wallet}
                    onClick={() =>
                      setFormData((prev) => ({
                        ...prev,
                        wallet_type: card.wallet as typeof prev.wallet_type,
                      }))
                    }
                    style={{
                      padding: 14,
                      borderRadius: 6,
                      border: isSelected ? '2px solid #10b981' : '1px solid #333',
                      background: isSelected ? '#064e3b' : '#0a0a0a',
                      cursor: 'pointer',
                      textAlign: 'center',
                    }}
                  >
                    <div style={{ fontSize: 15, fontWeight: 600, color: '#fff' }}>{card.label}</div>
                    <div style={{ fontSize: 11, color: '#999', marginTop: 4 }}>{card.desc}</div>
                  </div>
                )
              })}
            </div>
          </div>

          {/* Position Sizing Method — hidden for paper mode */}
          {formData.wallet_type === 'real' && (
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Position Sizing Method
            </label>
            <select
              name="position_sizing_method"
              value={formData.position_sizing_method}
              onChange={handleInputChange}
              style={{
                width: '100%',
                padding: 10,
                borderRadius: 4,
                border: '1px solid #444',
                background: '#0a0a0a',
                color: '#fff',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
            >
              <option value="fixed">Fixed Size</option>
              <option value="kelly">Kelly Criterion</option>
              <option value="half_kelly">Half Kelly (safer)</option>
            </select>
          </div>
          )}

          {/* Broker Type — only for real wallet */}
          {formData.wallet_type === 'real' && (
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Broker
            </label>
            <select
              name="broker_type"
              value={formData.broker_type}
              onChange={handleInputChange}
              style={{
                width: '100%',
                padding: 10,
                borderRadius: 4,
                border: '1px solid #444',
                background: '#0a0a0a',
                color: '#fff',
                fontSize: 13,
                boxSizing: 'border-box',
              }}
            >
              <option value="auto">Auto (fastest available)</option>
              <option value="kite">Zerodha Kite</option>
              <option value="delta">Delta Exchange</option>
            </select>
          </div>
          )}

          {/* Strategy Config (JSON) */}
          <div style={{ marginBottom: 16 }}>
            <StrategyTemplates onSelect={(config) => {
              setFormData((prev) => ({ ...prev, config }))
            }} />
          </div>

          {/* Structured Config Editor — hidden for manual mode */}
          {formData.automation_mode !== 'manual' && (
          <div style={{ marginBottom: 16 }}>
            <label style={{ display: 'block', marginBottom: 8, fontSize: 13, color: '#aaa' }}>
              Strategy Configuration
            </label>
            <StrategyConfigEditor
              value={formData.config}
              onChange={(config) => setFormData((prev) => ({ ...prev, config }))}
              automationMode={formData.automation_mode}
            />
          </div>
          )}

          {/* Actions */}
          <div style={{ display: 'flex', gap: 10, marginTop: 24 }}>
            <button
              type="button"
              onClick={onClose}
              style={{
                flex: 1,
                padding: 10,
                borderRadius: 4,
                border: '1px solid #444',
                background: '#1a1a1a',
                color: '#fff',
                cursor: 'pointer',
                fontSize: 13,
              }}
              disabled={isSubmitting}
            >
              Cancel
            </button>
            <button
              type="submit"
              style={{
                flex: 1,
                padding: 10,
                borderRadius: 4,
                border: 'none',
                background: '#065f46',
                color: '#fff',
                cursor: 'pointer',
                fontSize: 13,
                opacity: isSubmitting ? 0.6 : 1,
              }}
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Creating…' : 'Create Strategy'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

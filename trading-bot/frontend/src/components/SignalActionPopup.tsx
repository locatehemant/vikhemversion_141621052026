/**
 * SignalActionPopup — popup anchored to the yellow signal dot.
 * Shows signal details (instrument, direction, entry, SL, target, R:R)
 * with Approve (green) and Reject (red) buttons.
 */
import React, { useState, useEffect } from 'react'
import { tradesApi } from '@/api'
import toast from 'react-hot-toast'

interface SignalData {
  signal_id?: string
  strategy_id: string
  instrument: string
  direction: string
  entry?: number
  stop_loss?: number
  target?: number
  rr_ratio?: number
  valid_until?: string
  confidence?: number  // 0-100 confidence score
  factors?: string[]   // guiding factors
  suggested_quantity?: number  // Kelly-derived lot count
  position_value?: number      // suggested_quantity * entry
  kelly_fraction?: number      // half-Kelly fraction used
  vix_multiplier?: number      // VIX scaling factor
}

interface Props {
  signal: SignalData
  onClose: () => void
  onApproved: () => void
  onRejected: () => void
}

// Play notification sound for new signals (semi-auto mode)
function playNotificationSound() {
  try {
    const ctx = new AudioContext()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.type = 'sine'
    osc.frequency.value = 880
    gain.gain.value = 0.15
    osc.start()
    osc.stop(ctx.currentTime + 0.2)
    // Second beep
    const osc2 = ctx.createOscillator()
    const gain2 = ctx.createGain()
    osc2.connect(gain2)
    gain2.connect(ctx.destination)
    osc2.type = 'sine'
    osc2.frequency.value = 1100
    gain2.gain.value = 0.15
    osc2.start(ctx.currentTime + 0.25)
    osc2.stop(ctx.currentTime + 0.45)
  } catch {
    // AudioContext may not be available
  }
}

// Request browser notification permission and show notification
function showBrowserNotification(signal: SignalData) {
  if (!('Notification' in window)) return
  if (Notification.permission === 'granted') {
    new Notification(`Signal: ${signal.instrument} ${signal.direction?.toUpperCase()}`, {
      body: `Entry: ₹${signal.entry?.toFixed(2)} | R:R: ${signal.rr_ratio?.toFixed(1)}`,
      icon: '/favicon.ico',
      tag: `signal-${signal.signal_id}`,
    })
  } else if (Notification.permission !== 'denied') {
    Notification.requestPermission()
  }
}

export const SignalActionPopup: React.FC<Props> = ({ signal, onClose, onApproved, onRejected }) => {
  const [loading, setLoading] = useState<'approve' | 'reject' | null>(null)
  const [countdown, setCountdown] = useState<string>('')
  const [quantity, setQuantity] = useState<string>(String(signal.suggested_quantity ?? 1))

  // Play sound and show browser notification on new signal
  useEffect(() => {
    playNotificationSound()
    showBrowserNotification(signal)
  }, [signal.signal_id])

  useEffect(() => {
    if (!signal.valid_until) return
    const update = () => {
      const diff = new Date(signal.valid_until!).getTime() - Date.now()
      if (diff <= 0) {
        setCountdown('Expired')
        return
      }
      const min = Math.floor(diff / 60000)
      const sec = Math.floor((diff % 60000) / 1000)
      setCountdown(`${min}:${sec.toString().padStart(2, '0')}`)
    }
    update()
    const timer = setInterval(update, 1000)
    return () => clearInterval(timer)
  }, [signal.valid_until])

  const handleApprove = async () => {
    if (!signal.signal_id) { toast.error('No signal ID available'); return }
    const qty = parseInt(quantity, 10)
    if (!qty || qty < 1) { toast.error('Enter a valid lot size (≥ 1)'); return }
    setLoading('approve')
    try {
      await tradesApi.approveSignal(signal.signal_id, qty)
      toast.success(`Signal approved — executing ${qty} lot${qty > 1 ? 's' : ''}`)
      onApproved()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to approve signal')
    } finally {
      setLoading(null)
    }
  }

  const handleReject = async () => {
    if (!signal.signal_id) { toast.error('No signal ID available'); return }
    setLoading('reject')
    try {
      await tradesApi.rejectSignal(signal.signal_id, 'Manual reject from dashboard')
      toast('Signal rejected', { icon: '🚫' })
      onRejected()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to reject signal')
    } finally {
      setLoading(null)
    }
  }

  return (
    <>
      {/* Backdrop to catch outside clicks */}
      <div
        onClick={(e) => { e.stopPropagation(); onClose() }}
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 999,
          background: 'rgba(0,0,0,0.3)',
        }}
      />
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          position: 'fixed',
          top: '50%',
          left: '50%',
          transform: 'translate(-50%, -50%)',
          background: '#1f2937',
          border: '1px solid #374151',
          borderRadius: 8,
          padding: 16,
          minWidth: 280,
          zIndex: 1000,
          boxShadow: '0 8px 24px rgba(0,0,0,0.5)',
        }}
      >
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <span style={{ fontSize: 14, fontWeight: 600, color: '#fbbf24' }}>
          ⚠️ Pending Signal
        </span>
        <button onClick={onClose} style={{ background: 'none', border: 'none', color: '#9ca3af', cursor: 'pointer', fontSize: 16 }}>✕</button>
      </div>

      {/* Signal Details */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, fontSize: 12, marginBottom: 14 }}>
        <div>
          <span style={{ color: '#9ca3af' }}>Instrument</span>
          <div style={{ color: '#e5e7eb', fontWeight: 500 }}>{signal.instrument}</div>
        </div>
        <div>
          <span style={{ color: '#9ca3af' }}>Direction</span>
          <div style={{ color: signal.direction === 'long' ? '#34d399' : '#f87171', fontWeight: 500 }}>
            {signal.direction?.toUpperCase()}
          </div>
        </div>
        <div>
          <span style={{ color: '#9ca3af' }}>Entry</span>
          <div style={{ color: '#e5e7eb' }}>{signal.entry != null ? `₹${Number(signal.entry).toFixed(2)}` : '—'}</div>
        </div>
        <div>
          <span style={{ color: '#9ca3af' }}>R:R</span>
          <div style={{ color: '#e5e7eb', fontWeight: 600 }}>{signal.rr_ratio != null ? Number(signal.rr_ratio).toFixed(1) : '—'}</div>
        </div>
        <div>
          <span style={{ color: '#9ca3af' }}>Stop Loss</span>
          <div style={{ color: '#f87171' }}>{signal.stop_loss != null ? `₹${Number(signal.stop_loss).toFixed(2)}` : '—'}</div>
        </div>
        <div>
          <span style={{ color: '#9ca3af' }}>Target</span>
          <div style={{ color: '#34d399' }}>{signal.target != null ? `₹${Number(signal.target).toFixed(2)}` : '—'}</div>
        </div>
      </div>

      {/* Confidence Score */}
      {signal.confidence != null && (
        <div style={{ marginBottom: 10 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 4 }}>
            <span style={{ color: '#9ca3af' }}>Confidence</span>
            <span style={{
              fontWeight: 700,
              color: signal.confidence >= 70 ? '#34d399' : signal.confidence >= 40 ? '#fbbf24' : '#f87171',
            }}>
              {signal.confidence}%
            </span>
          </div>
          <div style={{ background: '#374151', borderRadius: 4, height: 6, overflow: 'hidden' }}>
            <div style={{
              width: `${Math.min(signal.confidence, 100)}%`,
              height: '100%',
              borderRadius: 4,
              background: signal.confidence >= 70 ? '#34d399' : signal.confidence >= 40 ? '#fbbf24' : '#f87171',
              transition: 'width 0.3s',
            }} />
          </div>
        </div>
      )}

      {/* Guiding Factors */}
      {signal.factors && signal.factors.length > 0 && (
        <div style={{ marginBottom: 10 }}>
          <span style={{ fontSize: 11, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Factors</span>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
            {signal.factors.map((f, i) => (
              <span key={i} style={{
                fontSize: 10,
                padding: '2px 6px',
                borderRadius: 3,
                background: '#1e3a5f',
                color: '#93c5fd',
              }}>
                {f}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Kelly Sizing Details */}
      {(signal.kelly_fraction != null || signal.vix_multiplier != null || signal.position_value != null) && (
        <div style={{ marginBottom: 10, padding: '6px 8px', background: '#111827', borderRadius: 4, border: '1px solid #1e3a5f' }}>
          <span style={{ fontSize: 11, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Position Sizing</span>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4, fontSize: 11 }}>
            {signal.kelly_fraction != null && (
              <div>
                <span style={{ color: '#6b7280' }}>Kelly ½f*</span>
                <span style={{ color: '#93c5fd', marginLeft: 4, fontWeight: 600 }}>
                  {(signal.kelly_fraction * 100).toFixed(1)}%
                </span>
              </div>
            )}
            {signal.vix_multiplier != null && (
              <div>
                <span style={{ color: '#6b7280' }}>VIX×</span>
                <span style={{ color: signal.vix_multiplier >= 1 ? '#34d399' : signal.vix_multiplier > 0 ? '#fbbf24' : '#f87171', marginLeft: 4, fontWeight: 600 }}>
                  {signal.vix_multiplier.toFixed(1)}
                </span>
              </div>
            )}
            {signal.suggested_quantity != null && (
              <div>
                <span style={{ color: '#6b7280' }}>Suggested Qty</span>
                <span style={{ color: '#e5e7eb', marginLeft: 4, fontWeight: 600 }}>{signal.suggested_quantity}</span>
              </div>
            )}
            {signal.position_value != null && (
              <div>
                <span style={{ color: '#6b7280' }}>Position Value</span>
                <span style={{ color: '#e5e7eb', marginLeft: 4, fontWeight: 600 }}>₹{signal.position_value.toLocaleString()}</span>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Countdown */}
      {countdown && (
        <div style={{ fontSize: 11, color: countdown === 'Expired' ? '#f87171' : '#9ca3af', marginBottom: 12, textAlign: 'center' }}>
          {countdown === 'Expired' ? '⏱ Signal expired' : `⏱ Expires in ${countdown}`}
        </div>
      )}

      {/* Lot Size Input */}
      <div style={{ marginBottom: 12 }}>
        <label style={{ fontSize: 11, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Lot Size / Quantity</label>
        <input
          type="number"
          min="1"
          value={quantity}
          onChange={(e) => setQuantity(e.target.value)}
          style={{
            width: '100%', padding: '6px 10px', borderRadius: 4,
            border: '1px solid #374151', background: '#111827', color: '#f3f4f6',
            fontSize: 14, outline: 'none',
          }}
        />
      </div>

      {/* Action Buttons */}
      <div style={{ display: 'flex', gap: 8 }}>
        <button
          onClick={handleApprove}
          disabled={loading !== null || countdown === 'Expired'}
          style={{
            flex: 1, padding: '8px 0', borderRadius: 4, border: 'none',
            background: countdown === 'Expired' ? '#374151' : '#065f46', color: '#fff',
            fontWeight: 600, fontSize: 13, cursor: loading || countdown === 'Expired' ? 'not-allowed' : 'pointer',
            opacity: loading === 'reject' ? 0.5 : 1,
          }}
        >
          {loading === 'approve' ? '...' : '✓ Approve'}
        </button>
        <button
          onClick={handleReject}
          disabled={loading !== null}
          style={{
            flex: 1, padding: '8px 0', borderRadius: 4, border: 'none',
            background: '#7f1d1d', color: '#fff',
            fontWeight: 600, fontSize: 13, cursor: loading ? 'not-allowed' : 'pointer',
            opacity: loading === 'approve' ? 0.5 : 1,
          }}
        >
          {loading === 'reject' ? '...' : '✗ Reject'}
        </button>
      </div>
    </div>
    </>
  )
}

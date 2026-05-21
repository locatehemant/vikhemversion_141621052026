/**
 * TotpSetupModal — Two-step 2FA enrollment via TOTP.
 * Step 1: Call /auth/totp/setup → display QR code (provisioning URI as data URL)
 * Step 2: User enters 6-digit code + current password → /auth/totp/confirm
 */
import React, { useState } from 'react'
import { authApi } from '@/api'
import toast from 'react-hot-toast'

interface Props {
  isOpen: boolean
  onClose: () => void
}

export const TotpSetupModal: React.FC<Props> = ({ isOpen, onClose }) => {
  const [step, setStep] = useState<'idle' | 'qr' | 'confirming' | 'done'>('idle')
  const [secret, setSecret] = useState('')
  const [_uri, setUri] = useState('')
  const [qrDataUrl, setQrDataUrl] = useState('')
  const [totpCode, setTotpCode] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [isLoading, setIsLoading] = useState(false)

  const handleSetup = async () => {
    setIsLoading(true)
    try {
      const { data } = await authApi.setupTotp()
      setSecret(data.secret)
      setUri(data.uri)
      // Generate QR code as SVG data URL using a simple QR encoding via canvas-free approach
      // We'll display the URI as text + manual entry option since qrcode.react isn't installed
      setQrDataUrl(data.uri)
      setStep('qr')
    } catch {
      toast.error('Failed to initialize 2FA setup')
    } finally {
      setIsLoading(false)
    }
  }

  const handleConfirm = async () => {
    if (totpCode.length !== 6) {
      toast.error('Enter a 6-digit code')
      return
    }
    if (!currentPassword) {
      toast.error('Current password required')
      return
    }
    setIsLoading(true)
    try {
      const api = (await import('@/api/client')).default
      await api.post('/auth/totp/confirm', {
        totp_code: totpCode,
        current_password: currentPassword,
      })
      setStep('done')
      toast.success('2FA enabled successfully!')
    } catch (err: any) {
      const msg = err?.response?.data?.detail || 'Confirmation failed'
      toast.error(msg)
    } finally {
      setIsLoading(false)
    }
  }

  const handleClose = () => {
    setStep('idle')
    setSecret('')
    setUri('')
    setTotpCode('')
    setCurrentPassword('')
    onClose()
  }

  if (!isOpen) return null

  return (
    <div style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
      <div style={{ background: '#1f2937', borderRadius: 12, padding: 32, maxWidth: 440, width: '100%', color: '#e5e7eb' }}>
        <h2 style={{ marginTop: 0 }}>Enable Two-Factor Authentication</h2>

        {step === 'idle' && (
          <>
            <p style={{ color: '#9ca3af', lineHeight: 1.6 }}>
              Add an extra layer of security to your account. You'll need an authenticator app
              (Google Authenticator, Authy, etc.) to scan the QR code.
            </p>
            <button
              onClick={handleSetup}
              disabled={isLoading}
              style={{ background: '#3b82f6', color: '#fff', border: 'none', borderRadius: 6, padding: '10px 24px', cursor: 'pointer', fontWeight: 500, width: '100%' }}
            >
              {isLoading ? 'Setting up...' : 'Begin Setup'}
            </button>
          </>
        )}

        {step === 'qr' && (
          <>
            <p style={{ color: '#9ca3af', marginBottom: 16 }}>
              Scan this QR code with your authenticator app, or enter the secret manually:
            </p>
            {/* QR code display - using a simple image from a QR API */}
            <div style={{ textAlign: 'center', marginBottom: 16 }}>
              <img
                src={`https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(qrDataUrl)}`}
                alt="TOTP QR Code"
                style={{ borderRadius: 8, background: '#fff', padding: 8 }}
                width={200}
                height={200}
              />
            </div>
            <div style={{ background: '#111827', borderRadius: 6, padding: 12, marginBottom: 20, wordBreak: 'break-all', fontSize: 13, fontFamily: 'monospace' }}>
              <div style={{ color: '#9ca3af', fontSize: 11, marginBottom: 4 }}>Manual entry key:</div>
              {secret}
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>6-Digit Code from App</label>
              <input
                type="text"
                maxLength={6}
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                placeholder="000000"
                style={{ width: '100%', padding: '8px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff', fontSize: 18, letterSpacing: 8, textAlign: 'center' }}
              />
            </div>
            <div style={{ marginBottom: 20 }}>
              <label style={{ fontSize: 12, color: '#9ca3af', display: 'block', marginBottom: 4 }}>Current Password (re-authentication)</label>
              <input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                style={{ width: '100%', padding: '8px 12px', borderRadius: 4, border: '1px solid #555', background: '#111', color: '#fff' }}
              />
            </div>
            <button
              onClick={handleConfirm}
              disabled={isLoading}
              style={{ background: '#10b981', color: '#fff', border: 'none', borderRadius: 6, padding: '10px 24px', cursor: 'pointer', fontWeight: 500, width: '100%' }}
            >
              {isLoading ? 'Verifying...' : 'Confirm & Enable 2FA'}
            </button>
          </>
        )}

        {step === 'done' && (
          <>
            <div style={{ textAlign: 'center', marginBottom: 20 }}>
              <div style={{ fontSize: 48, marginBottom: 12 }}>&#x2705;</div>
              <p style={{ color: '#34d399', fontWeight: 600 }}>Two-Factor Authentication Enabled</p>
              <p style={{ color: '#9ca3af', fontSize: 13 }}>You'll need your authenticator app code on every login.</p>
            </div>
            <button
              onClick={handleClose}
              style={{ background: '#374151', color: '#fff', border: 'none', borderRadius: 6, padding: '10px 24px', cursor: 'pointer', fontWeight: 500, width: '100%' }}
            >
              Done
            </button>
          </>
        )}

        {step !== 'done' && (
          <button
            onClick={handleClose}
            style={{ marginTop: 12, background: 'transparent', color: '#9ca3af', border: 'none', cursor: 'pointer', width: '100%', fontSize: 13 }}
          >
            Cancel
          </button>
        )}
      </div>
    </div>
  )
}

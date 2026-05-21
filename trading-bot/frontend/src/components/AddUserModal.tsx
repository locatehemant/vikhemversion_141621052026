import React, { useState } from 'react'
import { usersApi } from '@/api'
import type { UserRole } from '@/types'
import toast from 'react-hot-toast'

interface AddUserModalProps {
  isOpen: boolean
  onClose: () => void
  onUserCreated: () => void
}

export const AddUserModal: React.FC<AddUserModalProps> = ({
  isOpen,
  onClose,
  onUserCreated,
}) => {
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [role, setRole] = useState<UserRole>('trader')
  const [loading, setLoading] = useState(false)

  const validatePassword = (pwd: string): string => {
    if (pwd.length < 12) return 'Password must be at least 12 characters'
    if (!/[A-Z]/.test(pwd)) return 'Password must contain at least one uppercase letter'
    if (!/[a-z]/.test(pwd)) return 'Password must contain at least one lowercase letter'
    if (!/\d/.test(pwd)) return 'Password must contain at least one digit'
    if (!/[!@#$%^&*(),.?":{}|<>_\-\[\]\\;'/`~=+]/.test(pwd)) return 'Password must contain at least one special character'
    return ''
  }

  const handlePasswordChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newPassword = e.target.value
    setPassword(newPassword)
    setPasswordError(validatePassword(newPassword))
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!username.trim() || !email.trim() || !password.trim()) {
      toast.error('All fields are required')
      return
    }
    if (passwordError) {
      toast.error('Please fix password requirements')
      return
    }

    setLoading(true)
    try {
      await usersApi.create({
        username: username.trim(),
        email: email.trim(),
        password,
        role,
      })
      toast.success('User created successfully')
      setUsername('')
      setEmail('')
      setPassword('')
      setRole('trader')
      onUserCreated()
      onClose()
    } catch (error: unknown) {
      const errMsg =
        error instanceof Error ? error.message : 'Failed to create user'
      toast.error(errMsg)
    } finally {
      setLoading(false)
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
        background: 'rgba(0, 0, 0, 0.7)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1000,
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: '#1a1a2e',
          padding: 24,
          borderRadius: 8,
          width: '90%',
          maxWidth: 400,
          boxShadow: '0 4px 16px rgba(0, 0, 0, 0.5)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <h3 style={{ marginTop: 0, marginBottom: 16, color: '#fff' }}>
          Create New User
        </h3>
        <form onSubmit={handleSubmit}>
          <div style={{ marginBottom: 12 }}>
            <label
              style={{
                display: 'block',
                marginBottom: 4,
                color: '#ccc',
                fontSize: 12,
                fontWeight: 500,
              }}
            >
              Username
            </label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
              style={{
                width: '100%',
                padding: '8px 10px',
                background: '#0f0f1e',
                border: '1px solid #333',
                borderRadius: 4,
                color: '#fff',
                fontSize: 14,
                boxSizing: 'border-box',
              }}
            />
          </div>
          <div style={{ marginBottom: 12 }}>
            <label
              style={{
                display: 'block',
                marginBottom: 4,
                color: '#ccc',
                fontSize: 12,
                fontWeight: 500,
              }}
            >
              Email
            </label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Enter email"
              style={{
                width: '100%',
                padding: '8px 10px',
                background: '#0f0f1e',
                border: '1px solid #333',
                borderRadius: 4,
                color: '#fff',
                fontSize: 14,
                boxSizing: 'border-box',
              }}
            />
          </div>
          <div style={{ marginBottom: 12 }}>
            <label
              style={{
                display: 'block',
                marginBottom: 4,
                color: '#ccc',
                fontSize: 12,
                fontWeight: 500,
              }}
            >
              Password
            </label>
            <input
              type="password"
              value={password}
              onChange={handlePasswordChange}
              placeholder="Enter password (min 12 chars, uppercase, lowercase, digit, special)"
              style={{
                width: '100%',
                padding: '8px 10px',
                background: '#0f0f1e',
                border: passwordError ? '1px solid #f87171' : '1px solid #333',
                borderRadius: 4,
                color: '#fff',
                fontSize: 14,
                boxSizing: 'border-box',
              }}
            />
            {passwordError && (
              <div style={{ color: '#f87171', fontSize: 12, marginTop: 4 }}>
                {passwordError}
              </div>
            )}
          </div>
          <div style={{ marginBottom: 16 }}>
            <label
              style={{
                display: 'block',
                marginBottom: 4,
                color: '#ccc',
                fontSize: 12,
                fontWeight: 500,
              }}
            >
              Role
            </label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as UserRole)}
              style={{
                width: '100%',
                padding: '8px 10px',
                background: '#0f0f1e',
                border: '1px solid #333',
                borderRadius: 4,
                color: '#fff',
                fontSize: 14,
                boxSizing: 'border-box',
              }}
            >
              <option value="trader">Trader</option>
              <option value="admin">Admin</option>
            </select>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              type="submit"
              disabled={loading}
              style={{
                flex: 1,
                background: '#10b981',
                color: '#fff',
                border: 'none',
                borderRadius: 4,
                padding: '10px 16px',
                cursor: loading ? 'not-allowed' : 'pointer',
                opacity: loading ? 0.6 : 1,
                fontSize: 14,
                fontWeight: 500,
              }}
            >
              {loading ? 'Creating...' : 'Create User'}
            </button>
            <button
              type="button"
              onClick={onClose}
              disabled={loading}
              style={{
                flex: 1,
                background: '#6b7280',
                color: '#fff',
                border: 'none',
                borderRadius: 4,
                padding: '10px 16px',
                cursor: loading ? 'not-allowed' : 'pointer',
                opacity: loading ? 0.6 : 1,
                fontSize: 14,
                fontWeight: 500,
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

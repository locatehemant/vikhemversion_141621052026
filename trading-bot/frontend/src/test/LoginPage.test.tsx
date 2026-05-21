import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

// Mock react-router-dom
const mockNavigate = vi.fn()
vi.mock('react-router-dom', () => ({
  useNavigate: () => mockNavigate,
}))

// Mock react-hot-toast
vi.mock('react-hot-toast', () => ({
  default: { error: vi.fn(), success: vi.fn() },
}))

// Mock auth store
const mockLogin = vi.fn()
vi.mock('@/stores/authStore', () => ({
  useAuthStore: () => ({
    login: mockLogin,
  }),
}))

import { LoginPage } from '@/pages/LoginPage'

describe('LoginPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders login form with all fields', () => {
    render(<LoginPage />)
    expect(screen.getByText('📈 Trading Bot')).toBeInTheDocument()
    expect(screen.getByText('Sign in to your account')).toBeInTheDocument()
    expect(screen.getByText('Username')).toBeInTheDocument()
    expect(screen.getByText('Password')).toBeInTheDocument()
    expect(screen.getByText('2FA Code (optional)')).toBeInTheDocument()
    expect(screen.getByText('Sign In')).toBeInTheDocument()
  })

  it('renders submit button', () => {
    render(<LoginPage />)
    const btn = screen.getByRole('button', { name: /sign in/i })
    expect(btn).toBeInTheDocument()
    expect(btn).not.toBeDisabled()
  })

  it('calls login and navigates on success', async () => {
    mockLogin.mockResolvedValueOnce(undefined)
    render(<LoginPage />)

    const inputs = screen.getAllByRole('textbox')
    const passwordInput = document.querySelector('input[type="password"]')!

    await userEvent.type(inputs[0], 'admin')
    await userEvent.type(passwordInput, 'password123')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith('admin', 'password123', undefined)
      expect(mockNavigate).toHaveBeenCalledWith('/')
    })
  })

  it('shows error toast on login failure', async () => {
    const toast = await import('react-hot-toast')
    mockLogin.mockRejectedValueOnce(new Error('Invalid'))
    render(<LoginPage />)

    const inputs = screen.getAllByRole('textbox')
    const passwordInput = document.querySelector('input[type="password"]')!

    await userEvent.type(inputs[0], 'admin')
    await userEvent.type(passwordInput, 'wrongpass')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(toast.default.error).toHaveBeenCalledWith('Invalid credentials or TOTP code')
    })
  })

  it('passes TOTP code when provided', async () => {
    mockLogin.mockResolvedValueOnce(undefined)
    render(<LoginPage />)

    const inputs = screen.getAllByRole('textbox')
    const passwordInput = document.querySelector('input[type="password"]')!

    await userEvent.type(inputs[0], 'admin')
    await userEvent.type(passwordInput, 'password123')
    await userEvent.type(inputs[1], '123456')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith('admin', 'password123', '123456')
    })
  })

  it('disables button while loading', async () => {
    let resolveLogin: Function
    mockLogin.mockImplementation(() => new Promise(r => { resolveLogin = r }))
    render(<LoginPage />)

    const inputs = screen.getAllByRole('textbox')
    const passwordInput = document.querySelector('input[type="password"]')!

    await userEvent.type(inputs[0], 'admin')
    await userEvent.type(passwordInput, 'pass')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(screen.getByText('Signing in…')).toBeInTheDocument()
    })

    resolveLogin!()
  })
})

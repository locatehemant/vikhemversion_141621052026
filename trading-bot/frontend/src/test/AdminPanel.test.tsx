import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

// Mock API
const mockListUsers = vi.fn()
const mockDeactivate = vi.fn()
const mockDeleteUser = vi.fn()
vi.mock('@/api', () => ({
  usersApi: {
    list: () => mockListUsers(),
    deactivate: (id: string) => mockDeactivate(id),
    delete: (id: string) => mockDeleteUser(id),
  },
}))

// Mock toast
vi.mock('react-hot-toast', () => ({
  default: { error: vi.fn(), success: vi.fn() },
}))

// Mock AddUserModal
vi.mock('@/components/AddUserModal', () => ({
  AddUserModal: ({ isOpen }: { isOpen: boolean }) =>
    isOpen ? <div data-testid="add-user-modal">Add User Modal</div> : null,
}))

import { AdminPanel } from '@/components/AdminPanel'

describe('AdminPanel', () => {
  const mockUsers = [
    { id: '1', username: 'admin', email: 'admin@test.com', role: 'admin', is_active: true },
    { id: '2', username: 'trader', email: 'trader@test.com', role: 'trader', is_active: true },
    { id: '3', username: 'inactive', email: 'inactive@test.com', role: 'user', is_active: false },
  ]

  beforeEach(() => {
    vi.clearAllMocks()
    mockListUsers.mockResolvedValue({ data: mockUsers })
  })

  it('renders the admin panel header', async () => {
    render(<AdminPanel />)
    expect(screen.getByText('Admin Panel — Users')).toBeInTheDocument()
  })

  it('renders add user button', async () => {
    render(<AdminPanel />)
    expect(screen.getByText('+ Add User')).toBeInTheDocument()
  })

  it('loads and displays users', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      expect(screen.getByText('admin')).toBeInTheDocument()
      expect(screen.getByText('trader')).toBeInTheDocument()
      expect(screen.getByText('inactive')).toBeInTheDocument()
    })
  })

  it('displays user roles', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      expect(screen.getAllByText('admin').length).toBeGreaterThanOrEqual(1)
      expect(screen.getByText('trader')).toBeInTheDocument()
    })
  })

  it('displays active status', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      const yesElements = screen.getAllByText('Yes')
      const noElements = screen.getAllByText('No')
      expect(yesElements.length).toBe(2) // admin + trader
      expect(noElements.length).toBe(1) // inactive
    })
  })

  it('shows deactivate button for active users', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      const deactivateBtns = screen.getAllByText('Deactivate')
      expect(deactivateBtns.length).toBe(2) // admin + trader
    })
  })

  it('shows delete button for all users', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      const deleteBtns = screen.getAllByText('Delete')
      expect(deleteBtns.length).toBe(3)
    })
  })

  it('does not show deactivate for inactive users', async () => {
    render(<AdminPanel />)
    await waitFor(() => {
      // inactive user row should not have deactivate button
      const deactivateBtns = screen.getAllByText('Deactivate')
      expect(deactivateBtns.length).toBe(2) // Only 2 active users
    })
  })

  it('shows error toast on load failure', async () => {
    const toast = await import('react-hot-toast')
    mockListUsers.mockRejectedValue(new Error('Failed'))
    render(<AdminPanel />)
    await waitFor(() => {
      expect(toast.default.error).toHaveBeenCalledWith('Failed to load users')
    })
  })

  it('opens add user modal', async () => {
    render(<AdminPanel />)
    await userEvent.click(screen.getByText('+ Add User'))
    expect(screen.getByTestId('add-user-modal')).toBeInTheDocument()
  })

  it('displays table headers', async () => {
    render(<AdminPanel />)
    expect(screen.getByText('Username')).toBeInTheDocument()
    expect(screen.getByText('Email')).toBeInTheDocument()
    expect(screen.getByText('Role')).toBeInTheDocument()
    expect(screen.getByText('Active')).toBeInTheDocument()
    expect(screen.getByText('Actions')).toBeInTheDocument()
  })
})

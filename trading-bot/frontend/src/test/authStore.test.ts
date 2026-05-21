import { describe, it, expect, vi, beforeEach } from 'vitest'

// Mock sessionStorage
const storage: Record<string, string> = {}
Object.defineProperty(globalThis, 'sessionStorage', {
  value: {
    getItem: (key: string) => storage[key] ?? null,
    setItem: (key: string, value: string) => { storage[key] = value },
    removeItem: (key: string) => { delete storage[key] },
    clear: () => { for (const k in storage) delete storage[k] },
  },
  writable: true,
})

// Mock API modules
const mockAuthLogin = vi.fn()
const mockUsersMe = vi.fn()
vi.mock('@/api', () => ({
  authApi: { login: (...args: unknown[]) => mockAuthLogin(...args) },
  usersApi: { me: () => mockUsersMe() },
}))

vi.mock('@/api/client', () => ({
  default: { post: vi.fn().mockResolvedValue({}) },
  getToken: () => storage['csrf_token'] ?? null,
  setToken: (_t: string) => { /* no-op */ },
  clearToken: () => { /* no-op */ },
}))

import { useAuthStore } from '@/stores/authStore'

describe('authStore', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    for (const k in storage) delete storage[k]
    useAuthStore.setState({ user: null, isAuthenticated: false, isLoading: false })
  })

  it('initializes with null user and not authenticated', () => {
    const state = useAuthStore.getState()
    expect(state.user).toBeNull()
    expect(state.isAuthenticated).toBe(false)
    expect(state.isLoading).toBe(false)
  })

  it('login sets authenticated and fetches user', async () => {
    mockAuthLogin.mockResolvedValue({ data: { detail: 'Login successful' } })
    mockUsersMe.mockResolvedValue({ data: { id: '1', username: 'admin', role: 'admin', is_active: true } })

    await useAuthStore.getState().login('admin', 'password', undefined)

    const state = useAuthStore.getState()
    expect(state.isAuthenticated).toBe(true)
    expect(state.user?.username).toBe('admin')
    expect(state.isLoading).toBe(false)
  })

  it('login sets isLoading during request', async () => {
    let resolveLogin: Function
    mockAuthLogin.mockImplementation(() => new Promise(r => { resolveLogin = r }))

    const loginPromise = useAuthStore.getState().login('admin', 'pass')

    // isLoading should be true while pending
    expect(useAuthStore.getState().isLoading).toBe(true)

    // Resolve
    resolveLogin!({ data: { detail: 'Login successful' } })
    mockUsersMe.mockResolvedValue({ data: { id: '1', username: 'admin' } })

    try { await loginPromise } catch { /* ignore if test races */ }
  })

  it('logout clears user and auth state', async () => {
    useAuthStore.setState({ user: { id: '1', username: 'admin', email: 'a@b.c', role: 'admin', is_active: true }, isAuthenticated: true })

    await useAuthStore.getState().logout()

    const state = useAuthStore.getState()
    expect(state.user).toBeNull()
    expect(state.isAuthenticated).toBe(false)
  })

  it('fetchMe loads user when authenticated', async () => {
    storage['csrf_token'] = 'valid-csrf'
    mockUsersMe.mockResolvedValue({ data: { id: '2', username: 'trader', email: 'b@c.d', role: 'trader', is_active: true } })

    await useAuthStore.getState().fetchMe()

    expect(useAuthStore.getState().user?.username).toBe('trader')
  })

  it('fetchMe clears state on error', async () => {
    storage['csrf_token'] = 'some-csrf'
    useAuthStore.setState({ isAuthenticated: true })
    mockUsersMe.mockRejectedValue(new Error('401'))

    await useAuthStore.getState().fetchMe()

    const state = useAuthStore.getState()
    expect(state.user).toBeNull()
    expect(state.isAuthenticated).toBe(false)
  })

  it('login passes TOTP code', async () => {
    mockAuthLogin.mockResolvedValue({ data: { access_token: 'token' } })
    mockUsersMe.mockResolvedValue({ data: { id: '1', username: 'admin' } })

    await useAuthStore.getState().login('admin', 'pass', '123456')

    expect(mockAuthLogin).toHaveBeenCalledWith('admin', 'pass', '123456')
  })
})

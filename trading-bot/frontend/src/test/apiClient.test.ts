import { describe, it, expect, vi, beforeEach } from 'vitest'

// Mock sessionStorage
const storage: Record<string, string> = {}
const mockSessionStorage = {
  getItem: vi.fn((key: string) => storage[key] ?? null),
  setItem: vi.fn((key: string, value: string) => { storage[key] = value }),
  removeItem: vi.fn((key: string) => { delete storage[key] }),
  clear: vi.fn(() => { for (const k in storage) delete storage[k] }),
}
Object.defineProperty(globalThis, 'sessionStorage', { value: mockSessionStorage })

// Mock axios before importing client
vi.mock('axios', () => {
  const interceptors = {
    request: { use: vi.fn() },
    response: { use: vi.fn() },
  }
  const instance = {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    delete: vi.fn(),
    interceptors,
  }
  return {
    default: { create: vi.fn(() => instance) },
  }
})

import { getToken, setToken, clearToken } from '@/api/client'

describe('API Client — Token Management', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    for (const k in storage) delete storage[k]
  })

  it('getToken returns null when no token set', () => {
    expect(getToken()).toBeNull()
  })

  it('setToken stores token in sessionStorage', () => {
    setToken('test-token-123')
    expect(mockSessionStorage.setItem).toHaveBeenCalledWith('access_token', 'test-token-123')
  })

  it('getToken retrieves stored token', () => {
    storage['access_token'] = 'my-token'
    expect(getToken()).toBe('my-token')
  })

  it('clearToken removes token from sessionStorage', () => {
    storage['access_token'] = 'my-token'
    clearToken()
    expect(mockSessionStorage.removeItem).toHaveBeenCalledWith('access_token')
  })
})

describe('API Client — Request Interceptor', () => {
  it('axios instance is created with correct config', async () => {
    const axios = (await import('axios')).default
    expect(axios.create).toHaveBeenCalledWith(
      expect.objectContaining({
        baseURL: '/api',
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
        }),
      })
    )
  })
})

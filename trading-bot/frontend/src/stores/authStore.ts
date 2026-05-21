import { create } from 'zustand'
import type { User } from '@/types'
import { authApi, usersApi } from '@/api'
import api from '@/api/client'
import { getToken, setToken, clearToken } from '@/api/client'

interface AuthState {
  user: User | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (username: string, password: string, totp?: string) => Promise<void>
  logout: () => Promise<void>
  fetchMe: () => Promise<void>
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  // Phase 9: Check for csrf_token cookie as auth indicator (HttpOnly JWT not readable)
  isAuthenticated: !!getToken(),
  isLoading: false,

  login: async (username, password, totp) => {
    set({ isLoading: true })
    await authApi.login(username, password, totp)
    // Server sets HttpOnly cookie — no client-side token storage needed
    setToken('')  // no-op, kept for compat
    set({ isAuthenticated: true, isLoading: false })
    const me = await usersApi.me()
    set({ user: me.data })
  },

  logout: async () => {
    try {
      await api.post('/auth/logout')
    } catch { /* ignore */ }
    clearToken()
    set({ user: null, isAuthenticated: false })
  },

  fetchMe: async () => {
    try {
      const { data } = await usersApi.me()
      set({ user: data, isAuthenticated: true })
    } catch {
      clearToken()
      set({ user: null, isAuthenticated: false })
    }
  },
}))

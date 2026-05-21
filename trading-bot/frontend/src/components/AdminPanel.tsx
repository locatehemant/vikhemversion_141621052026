/**
 * AdminPanel — user management for admins.
 */
import React, { useEffect, useState } from 'react'
import { usersApi } from '@/api'
import type { User } from '@/types'
import toast from 'react-hot-toast'
import { AddUserModal } from './AddUserModal'

export const AdminPanel: React.FC = () => {
  const [users, setUsers] = useState<User[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [showAddUserModal, setShowAddUserModal] = useState(false)

  const loadUsers = () => {
    setIsLoading(true)
    usersApi.list().then(r => { setUsers(r.data); setIsLoading(false) }).catch(() => { toast.error('Failed to load users'); setIsLoading(false) })
  }

  useEffect(() => {
    loadUsers()
  }, [])

  const handleDeactivate = async (id: string, username: string) => {
    try {
      await usersApi.deactivate(id)
      loadUsers()
      toast.success(`User ${username} deactivated`)
    } catch (error: unknown) {
      const errMsg = error instanceof Error ? error.message : 'Failed to deactivate user'
      toast.error(errMsg)
    }
  }

  const handleDelete = async (id: string, username: string) => {
    if (!window.confirm(`Delete user ${username}? This cannot be undone.`)) return
    try {
      await usersApi.delete(id)
      loadUsers()
      toast.success(`User ${username} deleted`)
    } catch (error: unknown) {
      const errMsg = error instanceof Error ? error.message : 'Failed to delete user'
      toast.error(errMsg)
    }
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
        <h2 style={{ margin: 0 }}>Admin Panel — Users</h2>
        <button
          onClick={() => setShowAddUserModal(true)}
          style={{
            background: '#10b981',
            color: '#fff',
            border: 'none',
            borderRadius: 4,
            padding: '8px 16px',
            cursor: 'pointer',
            fontWeight: 500,
            fontSize: 14,
          }}
        >
          + Add User
        </button>
      </div>
      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 40 }}>
          <div style={{ border: '3px solid #374151', borderTop: '3px solid #3b82f6', borderRadius: '50%', width: 32, height: 32, animation: 'spin 1s linear infinite' }} />
          <style>{`@keyframes spin { to { transform: rotate(360deg) } }`}</style>
        </div>
      ) : (
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
        <thead>
          <tr style={{ borderBottom: '1px solid #333' }}>
            <th style={{ padding: 10, textAlign: 'left' }}>Username</th>
            <th>Email</th>
            <th>Role</th>
            <th>Active</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {users.map(u => (
            <tr key={u.id} style={{ borderBottom: '1px solid #1a1a2e' }}>
              <td style={{ padding: 10 }}>{u.username}</td>
              <td>{u.email}</td>
              <td><span style={{ color: u.role === 'admin' ? '#fbbf24' : '#9ca3af' }}>{u.role}</span></td>
              <td style={{ color: u.is_active ? '#34d399' : '#f87171' }}>{u.is_active ? 'Yes' : 'No'}</td>
              <td style={{ display: 'flex', gap: 8, alignItems: 'center', padding: 10 }}>
                {u.is_active && (
                  <button
                    onClick={() => handleDeactivate(u.id, u.username)}
                    style={{ background: '#7f1d1d', color: '#fff', border: 'none', borderRadius: 4, padding: '4px 12px', cursor: 'pointer' }}
                  >
                    Deactivate
                  </button>
                )}
                <button
                  onClick={() => handleDelete(u.id, u.username)}
                  style={{ background: '#991b1b', color: '#fff', border: 'none', borderRadius: 4, padding: '4px 12px', cursor: 'pointer' }}
                >
                  Delete
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      )}
      <AddUserModal
        isOpen={showAddUserModal}
        onClose={() => setShowAddUserModal(false)}
        onUserCreated={loadUsers}
      />
    </div>
  )
}

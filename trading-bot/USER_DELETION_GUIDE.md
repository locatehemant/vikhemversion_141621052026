# User Deletion (Hard Delete) Guide

## Overview
The hard delete endpoint (`DELETE /users/{user_id}/hard`) allows administrators to permanently remove a user from the system along with all their related data. This is a cascading delete that removes all records associated with the user to maintain database integrity.

## What Gets Deleted

When a user is hard-deleted, the following data is removed in order:

1. **Trades** - All trade records created by the user
2. **Signals** - All signals generated for the user
3. **Strategies** - All trading strategies owned by the user
4. **Wallets** - All wallet accounts owned by the user
5. **Portfolios** - All portfolio configurations owned by the user
6. **Audit Logs** - All audit entries associated with the user
7. **User** - The user account itself

This cascading order ensures no foreign key constraint violations occur.

## API Usage

### Endpoint
```
DELETE /users/{user_id}/hard
```

### Authentication
- **Required**: Admin role only
- **Header**: Authorization with admin JWT token

### Path Parameters
- `user_id` (UUID): The ID of the user to delete

### Example Request
```bash
curl -X DELETE "http://localhost/api/users/9fe9f400-703c-4906-9aa4-dd5c00d96161/hard" \
  -H "Authorization: Bearer <admin_token>"
```

### Response
- **Success**: `204 No Content` (empty response)
- **Error 400**: Admin trying to delete their own account
- **Error 404**: User not found
- **Error 500**: Database deletion failed (with error details)

## Admin Panel Usage

In the Admin Panel:
1. Navigate to the Users section
2. Find the user you want to delete
3. Click the "Delete" or trash icon next to their name
4. Confirm the deletion in the modal
5. Wait for the 204 response - user is now permanently deleted

## Safety Features

### 1. Self-Deletion Prevention
Admins cannot delete their own account via the hard delete endpoint.

**Error if attempted**:
```json
{
  "detail": "Cannot delete your own account"
}
```

**Workaround**: Another admin must delete the account, or use deactivation instead.

### 2. Verification
The endpoint verifies the deletion succeeded by querying for the user again. If the user still exists after deletion attempt, it returns:

```json
{
  "detail": "User deletion failed — please retry"
}
```

### 3. Transaction Rollback
If any deletion step fails, the entire operation is rolled back and no data is removed.

### 4. Audit Logging
Before the user is deleted, an audit log entry is created recording:
- Admin who performed the deletion
- User ID that was deleted
- Timestamp of the deletion
- Admin's username

Example audit entry:
```
Event: user_hard_deleted
Description: Admin john_admin hard-deleted user alice_trader (9fe9f400-703c-4906-9aa4-dd5c00d96161)
Timestamp: 2026-05-09T23:35:00Z
Admin ID: abc12345-...
```

## Database Behavior

### Foreign Key Cascades
The deletion handles tables with and without CASCADE constraints:

| Table | Has CASCADE | Handled By |
|-------|------------|------------|
| trades | ❌ No | Manual deletion in endpoint |
| signals | ❌ No | Manual deletion in endpoint |
| strategies | ✅ Yes | Database + endpoint backup |
| wallets | ✅ Yes | Database + endpoint backup |
| portfolios | ✅ Yes | Database + endpoint backup |
| audit_log | ❌ No (nullable) | Manual deletion in endpoint |

### Why Manual Deletion?
- **Audit Trail**: Some tables have nullable user_id for audit purposes
- **Data Integrity**: Explicit deletion ensures consistent behavior
- **Explicitness**: Code shows exactly what data is being removed

## Errors and Troubleshooting

### Error: "User deletion failed — please retry"
**Cause**: User still exists in database after deletion attempt

**Steps**:
1. Check database connection: `docker compose logs backend | grep -i error`
2. Verify user exists: `SELECT * FROM users WHERE id = '...'`
3. Manually delete related data and retry
4. Contact support if issue persists

### Error: "Cannot delete your own account"
**Cause**: Admin tried to delete their own user

**Solution**: Have another admin delete the account, or deactivate instead

### Error: "User not found"
**Cause**: User ID doesn't exist or was already deleted

**Solution**: Verify the correct user ID in the admin panel

### Error: 500 Internal Server Error
**Cause**: Database constraint or connection issue

**Steps**:
1. Check backend logs: `docker compose logs backend --tail 50`
2. Verify database is healthy: `docker compose ps | grep postgres`
3. If constraint error, manually delete orphaned records first

## API Client Code

### Frontend (TypeScript)
```typescript
import { usersApi } from '@/api'

// Delete a user
await usersApi.delete(userId)
  .then(() => {
    console.log('User deleted successfully')
    // Refresh users list
  })
  .catch((error) => {
    console.error('Deletion failed:', error.response?.data?.detail)
  })
```

### cURL
```bash
# Get admin token first
ADMIN_TOKEN=$(curl -X POST "http://localhost/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"Admin@TradingBot2026!"}' \
  | jq -r '.access_token')

# Delete user
curl -X DELETE "http://localhost/api/users/9fe9f400-703c-4906-9aa4-dd5c00d96161/hard" \
  -H "Authorization: Bearer $ADMIN_TOKEN"
```

## Related Endpoints

- **Soft Delete (Deactivate)**: `DELETE /users/{user_id}`
  - Only sets user as inactive
  - Preserves data for audit purposes
  - Can be reactivated

- **List Users**: `GET /users/`
  - View all users (active and inactive)

- **Get Audit Logs**: `GET /audit-logs/`
  - View deletion audit trail

## Implementation Details

### Code Location
File: `backend/app/api/endpoints/users.py`

### Key Features
- Uses SQLAlchemy async ORM
- Transactional: all-or-nothing deletion
- Proper error handling with rollback
- Comprehensive logging
- Admin-only authorization

### Performance
- Deletion of single user: ~100-500ms (depends on data volume)
- Scales with amount of user data (trades, signals, strategies)
- No impact on other users

## Best Practices

### When to Use Hard Delete
- ✅ Completely remove a user's account
- ✅ Data cleanup after testing
- ✅ GDPR/privacy compliance (right to be forgotten)
- ✅ Removing compromised accounts permanently

### When NOT to Use Hard Delete
- ❌ Temporary deactivation → Use soft delete instead
- ❌ Need audit trail → Use soft delete + deactivation log
- ❌ User might return → Use soft delete
- ❌ Operational mistake → Cannot undo (no restore available)

### Recommended Workflow
1. **Soft Delete First**: `DELETE /users/{user_id}` (deactivate)
2. **Review/Wait Period**: Keep data for audit purposes
3. **Then Hard Delete**: `DELETE /users/{user_id}/hard` if confirmed

## Data Recovery

**WARNING**: Hard deletion is PERMANENT. There is no undo or restore.

If you need to recover deleted data:
1. Check database backups: `docker compose exec postgres pg_dump`
2. Restore from backup if available
3. Contact your database administrator

It's recommended to:
- Take regular database backups
- Maintain audit logs
- Use soft delete for most scenarios
- Reserve hard delete for GDPR/legal compliance

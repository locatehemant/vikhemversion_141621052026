# Trading Bot — User Guide
## How to Run on Any Windows 11 System

---

## Table of Contents

1. [Prerequisites](#1-prerequisites)
2. [First-Time Setup](#2-first-time-setup)
3. [Starting the Application](#3-starting-the-application)
4. [Accessing the Dashboard](#4-accessing-the-dashboard)
5. [Admin Panel — Managing Users](#5-admin-panel--managing-users)
6. [Password Management](#6-password-management)
7. [Stopping the Application](#7-stopping-the-application)
8. [Updating the Application](#8-updating-the-application)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. Prerequisites

You only need **one tool** installed: **Docker Desktop**.

### Install Docker Desktop

1. Go to https://www.docker.com/products/docker-desktop/
2. Download the **Windows** installer
3. Run the installer (accepts defaults — WSL 2 backend is recommended)
4. Restart your PC when prompted
5. Open Docker Desktop and wait for it to show **"Engine running"** in the bottom-left

> **System Requirements**
> - Windows 11 (any edition)
> - 8 GB RAM minimum (16 GB recommended)
> - 20 GB free disk space
> - Internet connection (for first-time image downloads only)

### Verify Docker is working

Open **PowerShell** and run:
```powershell
docker --version
docker compose version
```
Both commands must return a version number. If either fails, reinstall Docker Desktop.

---

## 2. First-Time Setup

### Step 1 — Get the application files

If you received a ZIP:
```powershell
Expand-Archive trading-bot.zip -DestinationPath C:\trading-bot
cd C:\trading-bot\trading-bot
```

If you have the folder already (e.g., from this lab):
```powershell
cd "C:\Users\azureuser\odl-user-lab\odl-user-2215726_clabs-1\trading-bot"
```

### Step 2 — Configure your environment

Copy the example configuration file and edit it:
```powershell
Copy-Item .env.example .env
notepad .env
```

Fill in the following in `.env` (minimum required — everything else is optional):

| Variable | What to enter | Example |
|---|---|---|
| `DB_PASSWORD` | A strong database password | `MyDB$ecure2024` |
| `REDIS_PASSWORD` | A strong Redis password | `MyRedis$ecure2024` |
| `SECRET_KEY` | Random 64-char string (see below) | *(generated)* |
| `ENCRYPTION_KEY` | Random 64-char HEX string (see below) | *(generated)* |
| `FIRST_RUN_ADMIN_USERNAME` | Your admin login name | `admin` |
| `FIRST_RUN_ADMIN_PASSWORD` | A strong admin password | `Tr@ding$2024!` |

**Generate `SECRET_KEY`** (run in PowerShell):
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

**Generate `ENCRYPTION_KEY`** (run in PowerShell):
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

> `SECRET_KEY` is required for app startup (minimum 32 chars). `ENCRYPTION_KEY` is required for broker-secret encryption/decryption paths.

> **Optional broker keys** — only needed for live trading:
> - `KITE_API_KEY` / `KITE_API_SECRET` — from https://developers.kite.trade/
> - `DELTA_API_KEY` / `DELTA_API_SECRET` — from https://www.delta.exchange/app/account/api-keys
> - `TELEGRAM_BOT_TOKEN` — create a bot via @BotFather on Telegram

---

## 3. Starting the Application

### Easiest way — double-click the launcher

In File Explorer, navigate to the `trading-bot` folder and **double-click `start.bat`**.

The launcher will:
1. Check Docker is installed and running
2. Pull required Docker images (only on first run, ~700 MB)
3. Start all 8 services automatically
4. Print the URLs to access the app

### Manual way — PowerShell

```powershell
cd "C:\path\to\trading-bot"
docker compose up -d
```

Wait about 30–60 seconds for all services to become healthy, then check:
```powershell
docker compose ps
```

All services should show `(healthy)` or `Up`:
```
NAME                        STATUS
trading-bot-backend-1       Up (healthy)
trading-bot-celery_beat-1   Up
trading-bot-celery_worker-1 Up
trading-bot-flower-1        Up
trading-bot-frontend-1      Up
trading-bot-nginx-1         Up (healthy)
trading-bot-postgres-1      Up (healthy)
trading-bot-redis-1         Up (healthy)
```

---

## 4. Accessing the Dashboard

Once all services are running, open your browser:

| What | URL |
|---|---|
| **Main Dashboard** | http://localhost |
| **API Documentation** (Swagger) | http://localhost/api/docs |
| **Alternative API Docs** (ReDoc) | http://localhost/api/redoc |

### Logging In

1. Go to http://localhost
2. Enter your credentials:
   - **Username**: whatever you set as `FIRST_RUN_ADMIN_USERNAME` in `.env` (default: `admin`)
   - **Password**: whatever you set as `FIRST_RUN_ADMIN_PASSWORD` in `.env` (default: `changeme_strong_password`)
3. Click **Login**

> **Important**: The login uses the **app's own user accounts**, not your Zerodha or broker login.
> Broker API keys are configured separately in `.env` or via the Admin panel after login.

---

## 5. Admin Panel — Managing Users

The Admin Panel allows you to create and manage user accounts. Only users with **admin role** can access this panel.

### Accessing the Admin Panel

1. Log in to the dashboard with your admin account
2. In the top navigation, click **Admin** (or navigate directly to http://localhost/admin)
3. You will see the **Admin Panel — Users** page with a table of all active users

### Creating a New User

1. In the Admin Panel, click the green **+ Add User** button in the top-right corner
2. A modal form will appear with the following fields:
   - **Username**: Enter a unique username (required)
   - **Email**: Enter the user's email address (required)
   - **Password**: Set an initial password for the user (required)
     - Must be at least 12 characters long
     - Must contain at least one uppercase letter
     - Must contain at least one lowercase letter
     - Must contain at least one digit
     - Must contain at least one special character (!@#$%^&*(),.?":{}|<>_-[]\;'/`~=+)
   - **Role**: Select either:
     - **Trader** (standard trader, can create strategies and execute trades)
     - **Admin** (can manage users and access admin features)
3. Click **Create User** to add the new user to the system
4. A success notification will appear, and the user list will refresh automatically
5. Share the username and password with the new user (via secure channel — not email or chat)

> **Password Security**: Advise new users to change their password immediately after first login.

### Deactivating a User

1. In the Admin Panel user table, find the user you want to deactivate
2. If the user is active (marked "Yes" in the **Active** column), click the **Deactivate** button
3. A confirmation toast will appear
4. The user will no longer be able to log in, but their historical data (trades, strategies) is preserved

> **Note**: Deactivated users cannot be reactivated via the UI. Contact support if you need to restore a user account.

### Deleting a User

1. In the Admin Panel user table, find the user you want to remove permanently
2. Click the **Delete** button
3. Confirm the prompt — this action is permanent
4. The user will be removed from the system immediately

> **Warning**: Deleting a user removes the account record. Historical data linked to the user is not restored after deletion.

---

## 6. Password Management

### Changing Your Own Password (Admin/User)

Currently, password changes must be done via API or database. A self-service password change feature is coming in a future release.

**Temporary Solution — Change via API**:

1. Open your browser's **Developer Tools** (F12)
2. Go to the **Console** tab
3. Run the following command (replace `OLD_PASSWORD` and `NEW_PASSWORD` with actual values):

```javascript
fetch('/api/users/me/password', {
  method: 'PATCH',
  headers: {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${localStorage.getItem('access_token')}`
  },
  body: JSON.stringify({
    old_password: 'OLD_PASSWORD',
    new_password: 'NEW_PASSWORD'
  })
})
.then(r => r.json())
.then(d => console.log(d))
```

4. Press **Enter** and wait for the response
5. If successful, you'll see `{ "status": "ok" }` in the console
6. Log out and log back in with your new password

> **For Production**: Use the Swagger API documentation at http://localhost/api/docs to change passwords securely.

### Resetting a User's Password (Admin Only)

If a user forgets their password, an admin must reset it via the database:

1. Open a PowerShell terminal in the `trading-bot` folder
2. Run the following command:

```powershell
docker exec -it trading-bot-postgres-1 psql -U app -d trading_bot -c "UPDATE app_user SET hashed_password = 'reset_required' WHERE username = 'USERNAME';"
```

Replace `USERNAME` with the user's actual username.

3. Instruct the user to log in with a temporary password (e.g., `TempPassword123!`) using the console method above
4. The user should then change their password to something secure

> **Better Approach**: A password reset feature via email link is planned for a future version.

---

## 7. Stopping the Application

```powershell
cd "C:\path\to\trading-bot"
docker compose down
```

This stops all containers but **preserves your data** (trades, strategies, portfolio).

To stop AND delete all data (full reset):
```powershell
docker compose down -v
```
> ⚠️ The `-v` flag deletes the database and Redis volumes — all trades and settings are lost.

---

## 8. Updating the Application

```powershell
cd "C:\path\to\trading-bot"
docker compose down
docker compose pull
docker compose build
docker compose up -d
```

Your data is preserved because the database volume is not affected by rebuilds.

> **After updating `backend/requirements.txt`** (for example adding `flower`), always run
> `docker compose build backend celery_worker celery_beat flower` to rebuild all backend-based images.

---

## 9. Troubleshooting

### "Docker Desktop is not running"
Open Docker Desktop from the Start Menu and wait for the whale icon to appear in the system tray.

### Login fails with "Invalid credentials"
- Make sure you typed the username exactly as it appears in `.env` (case-sensitive)
- Default credentials: username `admin`, password `changeme_strong_password`
- If you changed `.env` after first run, the admin password in the database was already set — restart with `-v` to reset: `docker compose down -v && docker compose up -d`

### "Port 80 already in use"
Another application (IIS, another web server) is using port 80. Stop it or change the nginx port in `docker-compose.yml`:
```yaml
nginx:
  ports:
    - "8080:80"   # change 8080 to any free port
```
Then access the app at http://localhost:8080

### Backend keeps restarting
Check logs:
```powershell
docker logs trading-bot-backend-1 --tail 50
```

### Database connection errors
```powershell
docker logs trading-bot-postgres-1 --tail 20
```
Ensure `DB_USER`, `DB_PASSWORD`, `DB_NAME` in `.env` are set correctly.

### Check all service logs at once
```powershell
docker compose logs --tail 30
```

### Full restart (preserving data)
```powershell
docker compose restart
```

### View running service health
```powershell
docker compose ps
```

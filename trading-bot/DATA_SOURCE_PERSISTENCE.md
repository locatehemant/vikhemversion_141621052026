# Data Source Persistence Guide

## Overview
The application now includes persistent data source selection across sessions. When you select or deselect data sources (Dhan, NSE Live/jugaad-data, Delta Exchange), your preferences are saved and will be remembered even after navigating to other pages or logging back in.

> **Architecture note:** Dhan is the **primary** data source for all NSE market data. NSE Live (jugaad-data) serves as a **fallback** and is the sole source for India VIX and market breadth. Kite is used exclusively for **trade execution** and does not appear in data source routing.

## How It Works

### Initial Load (First Time)
When you first load the application or haven't set data source preferences yet:
- All **enabled** data sources are shown as selected by default
- "Enabled" means the data source has valid configuration and is available for use

### Saving Preferences
When you select/deselect data sources in the DataSourcePanel:
1. Frontend sends your selections to the backend API
2. Backend stores your preference in **Redis** with a per-user key: `user:{user_id}:active_data_sources`
3. Backend returns all data sources with your selections highlighted

### Across Page Navigation
Your selections persist when you:
- Navigate to other pages (Dashboard, Portfolio, etc.)
- Come back to the data source panel
- Data is loaded from Redis for your user account

### Across Sessions
Your preferences persist when you:
- Log out and log back in
- Close and reopen the browser
- Preferences stay in Redis until explicitly changed

## End-to-End Flow

```
User Selects NSE Live + Dhan
         ↓
Frontend sends: PUT /data/sources/active
    with body: { "active_sources": ["nse_live", "dhan"] }
         ↓
Backend validates sources and stores in Redis:
    user:9fe9f400-703c-4906-9aa4-dd5c00d96161:active_data_sources
    = ["nse_live", "dhan"]
         ↓
Backend returns DataSourcesResponse with:
    - sources: all available data sources with enabled flag
    - active_sources: ["nse_live", "dhan"]
         ↓
Frontend receives response and updates UI:
    NSE Live and Dhan checkboxes are checked
```

## API Endpoints

### Get Data Sources
```
GET /data/sources

Response:
{
  "sources": [
    {
      "name": "nse_live",
      "enabled": true,
      "connected": true,
      "last_fetch": "2026-05-18T10:30:00Z",
      "error": null
    },
    ...
  ],
  "active_sources": ["nse_live", "dhan"]  // User's selections or defaults
}
```

### Get Source Health
```
GET /data/source-health

Response:
{
  "sources": [
    {"name": "nse_live", "is_healthy": true, "consecutive_failures": 0, "uptime_pct": 100.0},
    {"name": "dhan", "is_healthy": true, "consecutive_failures": 0, "uptime_pct": 99.5},
    ...
  ],
  "active": ["nse_live", "dhan"]
}
```

### Update Data Sources
```
PUT /data/sources/active

Request:
{
  "active_sources": ["nse_live", "kite"]
}

Response: Same as GET /data/sources with updated selections
```

## Available Data Sources

| Source | Role | Configuration | Use Case |
|--------|------|---------------|----------|
| **Dhan** | **Primary** | Requires `DHAN_CLIENT_ID` & `DHAN_ACCESS_TOKEN` | Primary NSE live data, option chains (with native Greeks), historical OHLCV |
| **NSE Live (jugaad-data)** | **Fallback** | No auth required — always available | Fallback when Dhan unavailable; sole source for India VIX & market breadth |
| **Zerodha Kite** | **Execution only** | Requires `KITE_API_KEY` & `KITE_API_SECRET` | Trade execution only — **not used for market data** |
| **Delta Exchange** | **Crypto** | Requires `DELTA_API_KEY` & `DELTA_API_SECRET` | Crypto perpetuals via Delta Exchange API |

### Smart Data Source Router
The `DataSourceManager` automatically routes requests with failover:
- **NSE equity/index live:** Dhan → NSE Live (jugaad-data fallback)
- **NSE options chain:** Dhan → NSE Live (jugaad-data fallback)
- **NSE historical:** Dhan → NSE Live (jugaad-data fallback)
- **India VIX & market breadth:** NSE Live only (no Dhan equivalent — documented gap)
- **Crypto:** Delta (sole source)

> **Kite is excluded from all data failover chains.** It is used only for order placement and management.

Sources are health-monitored: 3 consecutive failures mark a source unhealthy (auto-recovers after 60s).

## Troubleshooting

### Issue: Data sources don't show as selected

**Cause**: Redis connection issue or first-time load without saved preferences

**Solution**: 
1. Check that Redis is running: `docker compose ps | grep redis`
2. Refresh the page
3. Select data sources again to trigger the save

### Issue: Selection lost after page refresh

**Cause**: Redis key expiration or session timeout

**Solution**:
1. Re-select your data sources
2. Verify Redis is storing the key: 
   ```bash
   docker compose exec redis redis-cli
   keys "user:*:active_data_sources"
   ```

### Issue: Data source appears disabled even though I selected it

**Cause**: The data source is not enabled in the backend configuration

**Solution**:
Check `.env` file:
- For Dhan (primary): Provide `DHAN_CLIENT_ID` and `DHAN_ACCESS_TOKEN`
- NSE Live (jugaad-data): Always enabled — no credentials needed (fallback)
- For Kite (execution only): Provide `KITE_API_KEY` and `KITE_API_SECRET`
- For Delta: Provide `DELTA_API_KEY` and `DELTA_API_SECRET`

## Storage Details

- **Storage Backend**: Redis (in-memory)
- **Key Format**: `user:{user_uuid}:active_data_sources`
- **Value Format**: JSON array of source names
- **Persistence**: Data persists across sessions as long as Redis container is running
- **Recovery**: If Redis is reset, preferences return to defaults on next load

## Code References

- **Frontend**: [DataSourcePanel.tsx](frontend/src/components/DataSourcePanel.tsx)
- **Backend API**: [data_sources.py](backend/app/api/endpoints/data_sources.py)
- **API Client**: [api/index.ts](frontend/src/api/index.ts) - `dataSourcesApi`

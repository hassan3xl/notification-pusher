# Integration Guide for Internal Apps

This guide explains how to integrate **Notification Pusher** into your internal **backend/API services** and **fullstack web applications**.

---

## 1. How the Architecture Works

1. **API / Backend Apps** authenticate to Notification Pusher using a scoped **API Key** (`X-API-Key: np_...`) and push notifications to a `channel` (for example `user_42` or `ops-alerts`).
2. **Fullstack Web Apps** use their own backend + API Key to mint a short-lived **Channel Token** (`POST /api/v1/auth/channel-token`) for each logged-in user.
3. **User Browsers** connect to Notification Pusher (via `notify-widget.js` or `socket.io-client`) using that `channel_token` to:
   - Receive real-time WebSocket notifications on their authorized channel
   - Fetch missed/unread notifications on page load
   - Mark notifications as read

> **Security Note:** Never expose your `X-API-Key` to browser/frontend code. Only pass short-lived `channel_token` JWTs to the browser.

---

## 2. Provision an API Key for Your App

1. Sign in to the Admin Dashboard (`/admin`).
2. Go to **API Keys** and create a key for your app (e.g., `name: "billing-service"`).
   - Optionally restrict `allowed_channels` via `POST /api/v1/admin/api-keys`:
     ```json
     {
       "name": "billing-service",
       "source_app": "billing-api",
       "allowed_channels": ["user_*", "billing-alerts"]
     }
     ```
3. Copy the `np_...` key immediately (it is hashed in the database and only shown once).

---

## 3. Integrating Backend / API Apps

### Option A: Python SDK (`libs/notify-python`)

Install from your monorepo/local path:
```bash
pip install ./libs/notify-python
```

Send notifications:
```python
import os
from notify_python import NotifyClient

notify = NotifyClient(
    base_url=os.environ["NOTIFY_BASE_URL"],  # e.g. "https://notify.internal.company.com"
    api_key=os.environ["NOTIFY_API_KEY"],    # e.g. "np_..."
    timeout=5.0,
    max_retries=2,
)

notify.send_notification(
    channel="user_42",
    title="Invoice Paid",
    body="Invoice #1042 for $49.00 has been processed.",
    category="success",  # info | success | warning | error
    recipient_id="42",
    payload={"invoice_id": "inv_1042", "url": "/invoices/1042"},
)
```

### Option B: Node.js / TypeScript SDK (`libs/notify-node`)

Install (requires Node.js 18+):
```bash
npm install ./libs/notify-node
```

Send notifications:
```javascript
const { NotifyClient } = require("notify-node");

const notify = new NotifyClient(
  process.env.NOTIFY_BASE_URL,
  process.env.NOTIFY_API_KEY,
  { timeoutMs: 5000, maxRetries: 2 }
);

await notify.sendNotification(
  "user_42",
  "Deployment Completed",
  "Version 2.4.0 is live.",
  { version: "2.4.0" },
  { category: "success", recipientId: "42" }
);
```

### Option C: Direct HTTP / REST (Any Language)

```bash
curl -X POST "${NOTIFY_BASE_URL}/api/v1/notifications/notify" \
  -H "X-API-Key: ${NOTIFY_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "channel": "user_42",
    "title": "Build Failed",
    "body": "Pipeline #881 failed on main.",
    "category": "error",
    "payload": { "pipeline_id": 881 }
  }'
```

---

## 4. Integrating Fullstack Web Apps

### Step 1: Mint a `channel_token` on Your App's Backend

In the route/controller that renders your app shell or returns the current user's session:

**Python (FastAPI / Flask / Django):**
```python
# After verifying the user is logged in to YOUR app:
token_resp = notify.create_channel_token(
    channel=f"user_{current_user.id}",
    expires_seconds=3600,
)
channel_token = token_resp["token"]
```

**Node.js (Express / Next.js / NestJS):**
```javascript
// After verifying the user is logged in to YOUR app:
const { token: channelToken } = await notify.createChannelToken(
  `user_${req.user.id}`,
  3600
);
```

### Step 2: Embed the Drop-In Widget on Your Frontend

Add the script tag to your layout (HTML, Jinja, EJS, Next.js, etc.):

```html
<!-- Optional bell badge & dropdown list -->
<span id="notif-badge" style="display:none">0</span>
<div id="notif-list">
  <div class="notify-empty">No new notifications</div>
</div>

<script
  src="https://notify.internal.company.com/static/notify-widget.js"
  data-server="https://notify.internal.company.com"
  data-channel="user_42"
  data-token="{{ channel_token }}"
  data-badge-selector="#notif-badge"
  data-list-selector="#notif-list"
  data-toast="true"
  data-load-history="true"
></script>
```

What the widget does automatically:
- Connects to Socket.IO and authenticates the room subscription using `data-token`.
- Loads unread notifications from `GET /api/v1/notifications/history?unread_only=true` on connect.
- Updates `#notif-badge` and prepends items to `#notif-list`.
- Marks an item as read (`POST /api/v1/notifications/{id}/read`) when clicked.
- Shows a toast popup (disable with `data-toast="false"`).
- Dispatches a `notify:notification` DOM event on `document`.

### Step 3: Custom Frontend Integration (React / Vue / Alpine)

If you prefer building your own UI instead of using the widget's DOM/toast helpers:

1. **Listen to the widget's DOM event** with `data-toast="false"`:
   ```javascript
   document.addEventListener("notify:notification", (event) => {
     const notification = event.detail;
     console.log("New notification:", notification);
   });
   ```

2. **Or connect directly with `socket.io-client` + `fetch`**:
   ```javascript
   import { io } from "socket.io-client";

   const NOTIFY_URL = "https://notify.internal.company.com";
   const channel = "user_42";
   const token = window.__CHANNEL_TOKEN__; // from your backend

   const socket = io(NOTIFY_URL, { transports: ["websocket", "polling"] });

   socket.on("connect", () => {
     socket.emit("subscribe", { channel, token });
   });

   socket.on("notification", (data) => {
     // Add to your React/Vue store
   });

   // Fetch unread history
   const history = await fetch(`${NOTIFY_URL}/api/v1/notifications/history?unread_only=true`, {
     headers: { Authorization: `Bearer ${token}` },
   }).then((r) => r.json());

   // Mark one as read
   await fetch(`${NOTIFY_URL}/api/v1/notifications/${id}/read`, {
     method: "POST",
     headers: { Authorization: `Bearer ${token}` },
   });

   // Mark all as read
   await fetch(`${NOTIFY_URL}/api/v1/notifications/read-all`, {
     method: "POST",
     headers: { Authorization: `Bearer ${token}` },
   });
   ```

---

## 5. Recommended Channel Naming Conventions

| Use Case | Channel Pattern | Example |
| :--- | :--- | :--- |
| Per-user notifications | `user_<user_id>` | `user_42` |
| Team / role alerts | `team_<slug>` | `team_finance` |
| App-wide / ops alerts | `app_<name>` | `app_billing` |

Pair these with `allowed_channels` on each API key (e.g. `["user_*"]`) so apps can only publish to their intended targets.

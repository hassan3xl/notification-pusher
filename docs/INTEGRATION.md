# AI Integration Prompt

Copy and paste the prompt below into your AI coding assistant inside any API or fullstack app you want to connect to the Notification Service.

---

```markdown
Integrate our internal Notification Service (`https://notification.mercanest.com.ng`) into this app.

### Rules
- Keep `NOTIFY_API_KEY` on the server/backend only (never expose `X-API-Key` to browser code).
- Store `NOTIFY_BASE_URL=https://notification.mercanest.com.ng` and `NOTIFY_API_KEY=<your_key>` in environment variables.
- Use channel naming: `user_<user_id>` for per-user notifications, or `team_<name>` / `app_<name>` for group alerts.

### 1. Backend / API Integration
Create a reusable notification helper/service in the backend that calls:

- **Send notification**
  - `POST https://notification.mercanest.com.ng/api/v1/notifications/notify`
  - Headers: `X-API-Key: <NOTIFY_API_KEY>`, `Content-Type: application/json`
  - Body:
    ```json
    {
      "channel": "user_123",
      "title": "Title",
      "body": "Message body",
      "category": "info",
      "recipient_id": "123",
      "payload": {}
    }
    ```
    (`category` is one of `info | success | warning | error`; `recipient_id` and `payload` are optional). Use a 5s timeout and retry transient 5xx/network errors.

### 2. Fullstack App Integration (skip if this is a backend-only API)
1. **Backend token endpoint / session data**:
   After authenticating the user in this app, call:
   - `POST https://notification.mercanest.com.ng/api/v1/auth/channel-token`
   - Headers: `X-API-Key: <NOTIFY_API_KEY>`, `Content-Type: application/json`
   - Body: `{ "channel": "user_<current_user_id>", "expires_seconds": 3600 }`
   - Response: `{ "token": "<jwt>", "channel": "user_<current_user_id>", "expires_seconds": 3600 }`
   Pass `token` and `channel` to the authenticated frontend.

2. **Frontend (choose the best fit for this codebase)**:
   - **Option A — Drop-in widget** (HTML / Jinja / templates):
     ```html
     <script
       src="https://notification.mercanest.com.ng/static/notify-widget.js"
       data-server="https://notification.mercanest.com.ng"
       data-channel="<channel>"
       data-token="<channel_token>"
       data-badge-selector="#notif-badge"
       data-list-selector="#notif-list"
       data-toast="true"
       data-load-history="true"
     ></script>
     ```
     (Listen to `document.addEventListener("notify:notification", (e) => ...)` if needed.)
   - **Option B — Custom UI** (React / Vue / Next.js):
     - Connect with `socket.io-client` to `https://notification.mercanest.com.ng`, on `connect` emit `subscribe` with `{ channel, token }`, and listen for `"notification"` events.
     - Use `Authorization: Bearer <channel_token>` for REST endpoints:
       - `GET /api/v1/notifications/history?unread_only=true&limit=20`
       - `GET /api/v1/notifications/unread-count`
       - `POST /api/v1/notifications/{id}/read`
       - `POST /api/v1/notifications/read-all`
```

# Internal Notification Pusher Service

A centralized internal notification microservice built with **FastAPI**, **Socket.IO (WebSockets)**, **Redis**, **PostgreSQL**, and **Jinja2**.

Backend services push notifications via REST APIs or SDKs; fullstack web apps subscribe to real-time channels over WebSockets using short-lived scoped channel tokens.

For step-by-step instructions on integrating this service into your other API and fullstack apps, see **[docs/INTEGRATION.md](docs/INTEGRATION.md)**.

---

## Key Features

- **Real-Time Delivery**: Socket.IO (ASGI) with Redis pub/sub for multi-worker horizontal scaling.
- **Authenticated Subscriptions**: Room subscriptions require a valid user JWT or a scoped `channel_token`.
- **Hashed & Scoped API Keys**: API keys are SHA-256 hashed in PostgreSQL and can be scoped to `source_app` and `allowed_channels` patterns.
- **Persistent Audit Trail & Unread Sync**: Notifications are stored in PostgreSQL with `history`, `unread-count`, `read`, and `read-all` endpoints.
- **Drop-In Frontend Widget**: `static/notify-widget.js` handles authenticated Socket.IO connections, unread history hydration, click-to-read, badges, and toast popups.
- **Python & Node.js SDKs**: Lightweight clients in `libs/notify-python` and `libs/notify-node` with timeouts and retries.

---

## Quick Start

1. Copy `.env.example` to `.env` and set strong values for `SECRET_KEY`, `ADMIN_BOOTSTRAP_PASSWORD`, and `CORS_ORIGINS`:
   ```bash
   cp .env.example .env
   ```

2. Start PostgreSQL, Redis, and the FastAPI + Socket.IO server:
   ```bash
   docker compose up --build -d
   ```

3. Open the Admin Dashboard at `http://localhost:8000/admin` and sign in with your configured bootstrap admin credentials.

---

## API Reference Summary

### Authentication & Tokens
- `POST /api/v1/auth/login` - Authenticate and receive access + refresh JWTs.
- `POST /api/v1/auth/refresh` - Rotate access + refresh JWTs.
- `POST /api/v1/auth/users` - Admin-only user creation.
- `POST /api/v1/auth/register` - Public registration (disabled by default; enable via `ALLOW_PUBLIC_REGISTRATION=true`).
- `POST /api/v1/auth/channel-token` - Mint a short-lived `channel_token` for frontend Socket.IO & history access (requires `X-API-Key`).
- `GET /api/v1/auth/me` - Current authenticated user info.

### Notifications
- `POST /api/v1/notifications/notify` - Dispatch a notification (requires `X-API-Key`).
- `GET /api/v1/notifications/history` - Fetch notification history (`?unread_only=true&limit=50&offset=0`).
- `GET /api/v1/notifications/unread-count` - Fetch unread notification count.
- `POST /api/v1/notifications/{notification_id}/read` - Mark a single notification as `read`.
- `POST /api/v1/notifications/read-all` - Mark all notifications in the channel as `read`.

### Admin
- `GET /api/v1/admin/stats` - System/user metrics and active WebSocket count.
- `GET /api/v1/admin/api-keys` - List API keys (returns `key_prefix` only).
- `POST /api/v1/admin/api-keys` - Create a new API key (raw `key` returned once).
- `POST /api/v1/admin/api-keys/{key_id}/revoke` - Revoke an API key.

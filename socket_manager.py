import os
import redis.asyncio as aioredis
import socketio
from jose import JWTError, jwt

from controllers.auth import SECRET_KEY, ALGORITHM, FASTAPI_ENV
from db.database import SessionLocal
from db import models

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
CORS_ORIGINS_RAW = os.getenv("CORS_ORIGINS", "")
SIO_CORS_ALLOWED_ORIGINS = (
    [origin.strip() for origin in CORS_ORIGINS_RAW.split(",") if origin.strip()]
    if CORS_ORIGINS_RAW
    else ("*" if FASTAPI_ENV != "production" else [])
)

r: aioredis.Redis | None = None
sio: socketio.AsyncServer | None = None

if REDIS_URL:
    try:
        r = aioredis.from_url(REDIS_URL, decode_responses=True)
        mgr = socketio.AsyncRedisManager(REDIS_URL)
        sio = socketio.AsyncServer(
            async_mode="asgi",
            client_manager=mgr,
            cors_allowed_origins=SIO_CORS_ALLOWED_ORIGINS,
        )
        print(f"[Socket.IO] Initialized AsyncServer with Redis manager: {REDIS_URL}")
    except Exception as e:
        if FASTAPI_ENV == "production":
            raise RuntimeError(f"[Socket.IO] Failed to initialize Redis manager in production: {e}") from e
        print(f"[Socket.IO] Failed to initialize Redis manager ({e}). Falling back to in-memory manager.")
        r = None
        sio = None

if sio is None:
    sio = socketio.AsyncServer(
        async_mode="asgi",
        cors_allowed_origins=SIO_CORS_ALLOWED_ORIGINS,
    )
    print("[Socket.IO] Initialized AsyncServer with in-memory manager (single-worker dev mode only).")


def _authorize_channel_subscription(token: str, channel: str) -> bool:
    """Validate JWT or scoped channel_subscribe token before allowing room entry."""
    if not token or not channel:
        return False
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return False

    token_type = payload.get("type", "access")
    if token_type == "channel_subscribe":
        return payload.get("channel") == channel

    if token_type == "access":
        username = payload.get("sub")
        if not username:
            return False
        db = SessionLocal()
        try:
            user = db.query(models.User).filter(models.User.username == username).first()
            if not user:
                return False
            if channel == "admin":
                return bool(user.is_admin)
            return bool(user.is_admin or user.username == channel)
        finally:
            db.close()

    return False


@sio.on("connect")
async def connect(sid, environ):
    if r is not None:
        try:
            await r.sadd("sio:active_connections", sid)
        except Exception as e:
            print(f"Error tracking socket connection in Redis: {e}")


@sio.on("disconnect")
async def disconnect(sid):
    if r is not None:
        try:
            await r.srem("sio:active_connections", sid)
        except Exception as e:
            print(f"Error tracking socket disconnection in Redis: {e}")


@sio.on("subscribe")
async def on_subscribe(sid, data):
    if not isinstance(data, dict):
        await sio.emit("subscribe_error", {"detail": "Invalid subscription payload"}, to=sid)
        return

    channel = data.get("channel")
    token = data.get("token")

    if not channel:
        await sio.emit("subscribe_error", {"detail": "Channel is required"}, to=sid)
        return

    if not _authorize_channel_subscription(token, channel):
        await sio.emit("subscribe_error", {"detail": "Unauthorized channel subscription"}, to=sid)
        return

    await sio.enter_room(sid, channel)
    await sio.emit("subscribed", {"channel": channel}, to=sid)

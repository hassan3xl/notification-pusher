import os
import redis
import socketio

REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
FASTAPI_ENV = os.getenv('FASTAPI_ENV', 'development').lower()

# Check if we should use Redis (don't use default localhost redis in production)
use_redis = True
if FASTAPI_ENV == 'production' and 'localhost' in REDIS_URL:
    print("[Socket.IO] Production environment detected but REDIS_URL is default (localhost). Disabling Redis manager.")
    use_redis = False

r = None
sio = None

if use_redis:
    try:
        r = redis.from_url(REDIS_URL)
        # Attempt a connection test to verify Redis is actually running
        r.ping()
        mgr = socketio.AsyncRedisManager(REDIS_URL)
        sio = socketio.AsyncServer(async_mode='asgi', client_manager=mgr, cors_allowed_origins='*')
        print(f"[Socket.IO] Initialized AsyncServer with Redis manager: {REDIS_URL}")
    except Exception as e:
        print(f"[Socket.IO] Failed to initialize Redis manager ({e}). Falling back to in-memory manager.")
        use_redis = False
        r = None

if not use_redis or sio is None:
    sio = socketio.AsyncServer(async_mode='asgi', cors_allowed_origins='*')
    print("[Socket.IO] Initialized AsyncServer with in-memory manager (scaling across multiple processes will NOT work without working Redis).")

# Setup Socket.IO Event Handlers
@sio.on('connect')
async def connect(sid, environ):
    if r is not None:
        try:
            # Keep track of active connections globally in Redis
            r.sadd("sio:active_connections", sid)
        except Exception as e:
            print(f"Error tracking socket connection in Redis: {e}")
    print(f"Client connected: {sid}")

@sio.on('disconnect')
async def disconnect(sid):
    if r is not None:
        try:
            r.srem("sio:active_connections", sid)
        except Exception as e:
            print(f"Error tracking socket disconnection in Redis: {e}")
    print(f"Client disconnected: {sid}")

@sio.on('subscribe')
async def on_subscribe(sid, data):
    channel = data.get('channel')
    token = data.get('token')  # Can validate JWT token here if needed
    
    if not channel:
        print(f"Subscription failed: no channel provided by client {sid}")
        return
        
    await sio.enter_room(sid, channel)
    print(f"Client {sid} joined room/channel: ${channel}")

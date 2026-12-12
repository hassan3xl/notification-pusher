from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, Header, HTTPException, status, Query
from sqlalchemy.orm import Session

from db.database import get_db
from socket_manager import sio
from config.limiter import rate_limiter
from db import models, schemas
from controllers import auth

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


def _is_channel_allowed(allowed_channels: Optional[List[str]], target_channel: str) -> bool:
    if not allowed_channels:
        return True
    for pattern in allowed_channels:
        if pattern.endswith("*"):
            if target_channel.startswith(pattern[:-1]):
                return True
        elif target_channel == pattern:
            return True
    return False


async def verify_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> models.ApiKey:
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid api key",
        )

    key_hash = auth.hash_api_key(x_api_key)
    api_key_entry = (
        db.query(models.ApiKey)
        .filter(
            models.ApiKey.key_hash == key_hash,
            models.ApiKey.is_active == True,
        )
        .first()
    )

    if not api_key_entry:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid api key",
        )
    return api_key_entry


# --- Ingest REST API (used by internal backend apps) ---
@router.post(
    "/notify",
    response_model=schemas.NotificationResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limiter)],
)
async def notify(
    payload: schemas.NotificationPushRequest,
    api_key_entry: models.ApiKey = Depends(verify_api_key),
    db: Session = Depends(get_db),
):
    channel_name = payload.channel.strip()
    if not channel_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="channel must not be empty",
        )

    if not _is_channel_allowed(api_key_entry.allowed_channels, channel_name):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"API key is not authorized to publish to channel '{channel_name}'",
        )

    source_app = api_key_entry.source_app or api_key_entry.name

    db_notification = models.Notification(
        channel=channel_name,
        recipient_id=payload.recipient_id,
        source_app=source_app,
        category=payload.category,
        title=payload.title,
        body=payload.body,
        payload=payload.payload,
        status="pending",
    )
    db.add(db_notification)
    db.commit()
    db.refresh(db_notification)

    try:
        notification_data = {
            "id": db_notification.id,
            "channel": db_notification.channel,
            "recipient_id": db_notification.recipient_id,
            "source_app": db_notification.source_app,
            "category": db_notification.category,
            "title": db_notification.title,
            "body": db_notification.body,
            "payload": db_notification.payload,
            "created_at": db_notification.created_at.isoformat(),
        }

        await sio.emit("notification", notification_data, room=db_notification.channel)
        await sio.emit("admin_notification", {**notification_data, "status": "sent"}, room="admin")

        db_notification.status = "sent"
        db.commit()
        db.refresh(db_notification)
    except Exception as e:
        print(f"Error emitting notification: {e}")
        db_notification.status = "failed"
        db.commit()
        db.refresh(db_notification)

    return db_notification


# --- Notification History ---
@router.get("/history", response_model=List[schemas.NotificationResponse])
def get_history(
    channel: Optional[str] = Query(None, description="Filter history by channel (admin only)"),
    unread_only: bool = Query(False, description="Return only unread notifications"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    access: Dict[str, Any] = Depends(auth.get_channel_access),
    db: Session = Depends(get_db),
):
    query = db.query(models.Notification)

    if not access["is_admin"]:
        query = query.filter(models.Notification.channel == access["channel"])
    elif channel:
        query = query.filter(models.Notification.channel == channel)

    if unread_only:
        query = query.filter(models.Notification.status != "read")

    return (
        query.order_by(models.Notification.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/unread-count")
def get_unread_count(
    channel: Optional[str] = Query(None, description="Filter by channel (admin only)"),
    access: Dict[str, Any] = Depends(auth.get_channel_access),
    db: Session = Depends(get_db),
):
    query = db.query(models.Notification).filter(models.Notification.status != "read")

    if not access["is_admin"]:
        query = query.filter(models.Notification.channel == access["channel"])
    elif channel:
        query = query.filter(models.Notification.channel == channel)

    return {"unread_count": query.count()}


# --- Mark as Read ---
@router.post("/{notification_id}/read", response_model=schemas.NotificationResponse)
def mark_read(
    notification_id: str,
    access: Dict[str, Any] = Depends(auth.get_channel_access),
    db: Session = Depends(get_db),
):
    notification = (
        db.query(models.Notification)
        .filter(models.Notification.id == notification_id)
        .first()
    )
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )

    if not access["is_admin"] and notification.channel != access["channel"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this notification",
        )

    notification.status = "read"
    notification.read_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(notification)
    return notification


@router.post("/read-all")
def mark_all_read(
    channel: Optional[str] = Query(None, description="Target channel (admin only)"),
    access: Dict[str, Any] = Depends(auth.get_channel_access),
    db: Session = Depends(get_db),
):
    target_channel = channel if (access["is_admin"] and channel) else access["channel"]
    now = datetime.now(timezone.utc)

    updated = (
        db.query(models.Notification)
        .filter(
            models.Notification.channel == target_channel,
            models.Notification.status != "read",
        )
        .update({"status": "read", "read_at": now}, synchronize_session=False)
    )
    db.commit()
    return {"updated": updated, "channel": target_channel}

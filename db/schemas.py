from pydantic import BaseModel, Field
from typing import Any, Optional, Dict, List
from datetime import datetime


class UserBase(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)


class UserCreate(UserBase):
    password: str = Field(..., min_length=8)


class AdminUserCreate(UserCreate):
    is_admin: bool = False


class UserResponse(UserBase):
    id: int
    is_admin: bool
    created_at: datetime

    class Config:
        from_attributes = True


class UserLogin(BaseModel):
    username: str
    password: str


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    source_app: Optional[str] = Field(default=None, max_length=100)
    allowed_channels: Optional[List[str]] = Field(
        default=None,
        description="Optional list of allowed channel names or prefixes (e.g. ['user_*', 'billing']).",
    )


class ApiKeyResponse(BaseModel):
    id: int
    key_prefix: str
    key: Optional[str] = Field(default=None, description="Only returned once when the key is created.")
    name: str
    source_app: Optional[str] = None
    allowed_channels: Optional[List[str]] = None
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class NotificationPushRequest(BaseModel):
    channel: str = Field(..., min_length=1, description="Target channel or user room (e.g. 'user_123')")
    title: str = Field(..., min_length=1, description="Notification title")
    body: str = Field(..., min_length=1, description="Notification body content")
    recipient_id: Optional[str] = Field(default=None, description="Optional explicit recipient user ID")
    category: str = Field(default="info", description="Notification category: info, success, warning, error")
    payload: Optional[Dict[str, Any]] = Field(default=None, description="Optional extra custom JSON payload data")


class NotificationResponse(BaseModel):
    id: str
    channel: str
    recipient_id: Optional[str] = None
    source_app: Optional[str] = None
    category: str = "info"
    title: str
    body: str
    payload: Optional[Dict[str, Any]] = None
    status: str
    created_at: datetime
    read_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class TokenData(BaseModel):
    username: Optional[str] = None


class ChannelTokenRequest(BaseModel):
    channel: str = Field(..., min_length=1, description="Channel to authorize for subscription/history")
    expires_seconds: Optional[int] = Field(default=3600, ge=60, le=86400)


class ChannelTokenResponse(BaseModel):
    token: str
    channel: str
    expires_seconds: int

import os
import hashlib
import warnings
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from fastapi import Depends, HTTPException, status, Request, Response
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
import bcrypt
from sqlalchemy.orm import Session
from db.database import get_db
from db import models, schemas

# Environment & Secret configuration
FASTAPI_ENV = os.getenv("FASTAPI_ENV", "development").lower()
IS_PRODUCTION = FASTAPI_ENV == "production"

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    if IS_PRODUCTION:
        raise RuntimeError("SECRET_KEY environment variable must be set in production.")
    SECRET_KEY = "dev-insecure-secret-key-change-me"
    warnings.warn(
        "SECRET_KEY is not set; using an insecure development fallback. Set SECRET_KEY in .env.",
        RuntimeWarning,
        stacklevel=2,
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
CHANNEL_TOKEN_EXPIRE_SECONDS = int(os.getenv("CHANNEL_TOKEN_EXPIRE_SECONDS", "3600"))

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login", auto_error=False)


def hash_api_key(raw_key: str) -> str:
    """Return a SHA-256 hex digest of a raw API key for safe storage and lookup."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(pwd_bytes, salt)
    return hashed.decode("utf-8")


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta if expires_delta else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta if expires_delta else timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    )
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_channel_token(channel: str, expires_seconds: Optional[int] = None) -> str:
    """Create a short-lived JWT scoped to subscribing/reading a specific notification channel."""
    ttl = expires_seconds if expires_seconds is not None else CHANNEL_TOKEN_EXPIRE_SECONDS
    expire = datetime.now(timezone.utc) + timedelta(seconds=ttl)
    to_encode = {
        "channel": channel,
        "type": "channel_subscribe",
        "exp": expire,
    }
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def set_auth_cookies(response: Response, access_token: str, refresh_token: Optional[str] = None) -> None:
    """Set HttpOnly authentication cookies with environment-appropriate Secure flag."""
    response.set_cookie(
        key="admin_token",
        value=access_token,
        httponly=True,
        max_age=3600 * 24,
        samesite="lax",
        secure=IS_PRODUCTION,
    )
    if refresh_token is not None:
        response.set_cookie(
            key="admin_refresh_token",
            value=refresh_token,
            httponly=True,
            max_age=3600 * 24 * 7,
            samesite="lax",
            secure=IS_PRODUCTION,
        )


def _try_refresh_from_cookie(request: Request, response: Optional[Response]) -> Optional[str]:
    refresh_token = request.cookies.get("admin_refresh_token")
    if not refresh_token:
        return None
    try:
        payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") == "refresh":
            username = payload.get("sub")
            if username:
                new_access_token = create_access_token(data={"sub": username})
                if response:
                    set_auth_cookies(response, new_access_token)
                return username
    except JWTError:
        return None
    return None


# Read token from Authorization Header or Cookie (for Admin Dashboard)
async def get_current_user(
    request: Request,
    response: Response = None,
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    is_cookie_auth = False
    if not token:
        token = request.cookies.get("admin_token")
        if token:
            is_cookie_auth = True

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token:
        username = _try_refresh_from_cookie(request, response)
        if not username:
            raise credentials_exception
        user = db.query(models.User).filter(models.User.username == username).first()
        if user is None:
            raise credentials_exception
        return user

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: Optional[str] = payload.get("sub")
        if username is None or payload.get("type", "access") != "access":
            raise credentials_exception
        token_data = schemas.TokenData(username=username)
    except JWTError:
        if is_cookie_auth:
            refreshed_username = _try_refresh_from_cookie(request, response)
            if refreshed_username:
                user = db.query(models.User).filter(models.User.username == refreshed_username).first()
                if user:
                    return user
        raise credentials_exception

    user = db.query(models.User).filter(models.User.username == token_data.username).first()
    if user is None:
        raise credentials_exception
    return user


async def get_current_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The user does not have enough privileges",
        )
    return current_user


async def get_channel_access(
    request: Request,
    response: Response = None,
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Resolve channel read/ack access from either:
    - A scoped channel_subscribe JWT (minted by an internal backend app for its end-users)
    - A standard User JWT / dashboard cookie
    """
    if token:
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("type") == "channel_subscribe":
                channel = payload.get("channel")
                if not channel:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid channel token",
                    )
                return {"is_admin": False, "username": None, "channel": channel}
        except JWTError:
            pass

    user = await get_current_user(request=request, response=response, token=token, db=db)
    return {"is_admin": user.is_admin, "username": user.username, "channel": user.username}

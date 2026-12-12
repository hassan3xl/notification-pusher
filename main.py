import os
import warnings
from dotenv import load_dotenv

load_dotenv()

import uvicorn
import socketio
from fastapi import FastAPI, Depends, Request, Form, status, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from db.database import engine, get_db, Base
from socket_manager import sio
from db import models
from controllers import auth

# Import APIRouters
from routes.auth import router as auth_router, ALLOW_PUBLIC_REGISTRATION
from routes.notifications import router as notifications_router
from routes.admin import router as admin_router

# Create database tables automatically (use Alembic for production schema migrations)
Base.metadata.create_all(bind=engine)


def seed_admin_user():
    db = next(get_db())
    try:
        admin_user = db.query(models.User).filter(models.User.is_admin == True).first()
        if not admin_user:
            bootstrap_username = os.getenv("ADMIN_BOOTSTRAP_USERNAME", "admin")
            bootstrap_password = os.getenv("ADMIN_BOOTSTRAP_PASSWORD")
            if not bootstrap_password:
                if auth.IS_PRODUCTION:
                    warnings.warn(
                        "No admin user exists and ADMIN_BOOTSTRAP_PASSWORD is not set; skipping admin seed.",
                        RuntimeWarning,
                    )
                    return
                bootstrap_password = "admin"
                warnings.warn(
                    "Seeding dev admin with default password. Set ADMIN_BOOTSTRAP_PASSWORD in .env.",
                    RuntimeWarning,
                )

            hashed_pwd = auth.get_password_hash(bootstrap_password)
            default_admin = models.User(
                username=bootstrap_username,
                hashed_password=hashed_pwd,
                is_admin=True,
            )
            db.add(default_admin)
            db.commit()
            print(f"Bootstrap admin created (username: '{bootstrap_username}')")
    except Exception as e:
        print(f"Failed to seed default admin: {e}")
    finally:
        db.close()


seed_admin_user()

app = FastAPI(
    title="Notification Server",
    description="Internal FastAPI + PostgreSQL + Redis Notification microservice with Admin Dashboard",
    version="2.1.0",
)

# CORS Configuration (explicit allowlist in production)
cors_origins_env = os.getenv("CORS_ORIGINS", "")
if cors_origins_env:
    allow_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]
else:
    allow_origins = ["http://localhost:3000", "http://localhost:8000", "http://127.0.0.1:8000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API Routers
app.include_router(auth_router)
app.include_router(notifications_router)
app.include_router(admin_router)

# Mount Static Files
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Template Engine Configuration
templates = Jinja2Templates(directory="templates")


# --- Admin Dashboard Web Views ---

@app.get("/", response_class=RedirectResponse)
def root_redirect():
    return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)


@app.get("/admin", response_class=HTMLResponse)
async def get_admin_dashboard(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get("admin_token")
    if not token:
        refresh_token = request.cookies.get("admin_refresh_token")
        if not refresh_token:
            return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    try:
        current_user = await auth.get_current_user(request, response=response, token=token, db=db)
    except Exception:
        response_redirect = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
        response_redirect.delete_cookie("admin_token")
        response_redirect.delete_cookie("admin_refresh_token")
        return response_redirect

    # Short-lived token so dashboard JS can authenticate Socket.IO room subscriptions
    # without exposing HttpOnly auth cookies to JavaScript.
    socket_token = auth.create_access_token(data={"sub": current_user.username})

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={"user": current_user, "socket_token": socket_token},
    )


@app.get("/admin/login", response_class=HTMLResponse)
def get_admin_login(request: Request, error: str = None):
    token = request.cookies.get("admin_token")
    if token:
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request=request, name="login.html", context={"error": error})


@app.post("/admin/login", response_class=HTMLResponse)
def post_admin_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.username == username).first()
    if not user or not auth.verify_password(password, user.hashed_password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Invalid username or password."},
        )

    access_token = auth.create_access_token(data={"sub": user.username})
    refresh_token = auth.create_refresh_token(data={"sub": user.username})
    response = RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    auth.set_auth_cookies(response, access_token, refresh_token)
    return response


@app.get("/admin/register", response_class=HTMLResponse)
def get_admin_register(request: Request):
    if not ALLOW_PUBLIC_REGISTRATION:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    token = request.cookies.get("admin_token")
    if token:
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request=request, name="register.html", context={"error": None, "success": None}
    )


@app.post("/admin/register", response_class=HTMLResponse)
def post_admin_register(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    if not ALLOW_PUBLIC_REGISTRATION:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": "Public registration is disabled. Contact an administrator.", "success": None},
            status_code=status.HTTP_403_FORBIDDEN,
        )

    existing_user = db.query(models.User).filter(models.User.username == username).first()
    if existing_user:
        return templates.TemplateResponse(
            request=request,
            name="register.html",
            context={"error": "Username is already registered.", "success": None},
        )

    hashed_pwd = auth.get_password_hash(password)
    user_count = db.query(models.User).count()
    is_admin = user_count == 0

    new_user = models.User(
        username=username,
        hashed_password=hashed_pwd,
        is_admin=is_admin,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context={"error": None, "success": "Account created successfully! You can now sign in."},
    )


@app.get("/admin/logout", response_class=RedirectResponse)
def get_admin_logout():
    response = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie("admin_token")
    response.delete_cookie("admin_refresh_token")
    return response


# Wrap FastAPI app with Socket.IO ASGIApp
socket_app = socketio.ASGIApp(sio, other_asgi_app=app)

if __name__ == "__main__":
    uvicorn.run("main:socket_app", host="0.0.0.0", port=8000, reload=True)

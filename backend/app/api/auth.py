from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr
from sqlalchemy import select

from app.api.deps import get_current_user
from app.core.security import create_access_token, get_password_hash, verify_password
from app.db.models import User
from app.db.session import AsyncSessionLocal
from app.models.user import UserOut

router = APIRouter()


class RegisterInput(BaseModel):
    email: EmailStr
    full_name: str
    password: str
    role: str = "student"


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


async def issue_token(user: User) -> Token:
    return Token(access_token=create_access_token(subject=user.id))


@router.post("/register", response_model=UserOut)
async def register(payload: RegisterInput):
    async with AsyncSessionLocal() as db:
        existing = await db.scalar(select(User).where(User.email == payload.email))
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered")
        user = User(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=get_password_hash(payload.password),
            role=payload.role if payload.role in {"student", "teacher"} else "student",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return UserOut(id=user.id, email=user.email, full_name=user.full_name, is_active=True)


@router.post("/login", response_model=Token)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    async with AsyncSessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == form_data.username))
    if not user or not user.password_hash or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    return await issue_token(user)


@router.post("/demo-login", response_model=Token)
async def demo_login():
    async with AsyncSessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == "demo@gapfinder.ai"))
        if not user:
            user = User(
                email="demo@gapfinder.ai",
                full_name="Demo Student",
                password_hash=get_password_hash("demo123"),
                role="student",
                is_verified=True,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
    return await issue_token(user)


@router.get("/me", response_model=UserOut)
async def me(current_user: UserOut = Depends(get_current_user)):
    return current_user

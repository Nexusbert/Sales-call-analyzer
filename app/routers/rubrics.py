import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models.db_models import User, Rubric
from app.services.scoring import DEFAULT_RUBRIC_SECTIONS

router = APIRouter(prefix="/rubrics", tags=["rubrics"])


class RubricCreate(BaseModel):
    name: str
    sections: list[dict]
    is_default: bool = False


@router.post("")
async def create_rubric(
    payload: RubricCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.is_default:
        # unset any existing default for this user
        existing = await db.execute(
            select(Rubric).where(Rubric.user_id == current_user.id, Rubric.is_default.is_(True))
        )
        for r in existing.scalars().all():
            r.is_default = False

    rubric = Rubric(
        user_id=current_user.id,
        name=payload.name,
        sections=payload.sections,
        is_default=payload.is_default,
    )
    db.add(rubric)
    await db.commit()
    await db.refresh(rubric)
    return {"id": str(rubric.id), "name": rubric.name}


@router.get("")
async def list_rubrics(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Rubric).where(Rubric.user_id == current_user.id))
    rubrics = result.scalars().all()

    if not rubrics:
        # Seed a default rubric on first access so users always have something to score against
        default = Rubric(
            user_id=current_user.id,
            name="Default Sales Rubric",
            sections=DEFAULT_RUBRIC_SECTIONS,
            is_default=True,
        )
        db.add(default)
        await db.commit()
        await db.refresh(default)
        rubrics = [default]

    return [
        {"id": str(r.id), "name": r.name, "is_default": r.is_default, "sections": r.sections}
        for r in rubrics
    ]


@router.get("/{rubric_id}")
async def get_rubric(
    rubric_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rubric = await db.get(Rubric, rubric_id)
    if rubric is None or rubric.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Rubric not found")
    return {"id": str(rubric.id), "name": rubric.name, "sections": rubric.sections}

"""The debrief endpoint. A thin handler; the reading is in the service."""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db
from schemas.debrief import DebriefResponse
from services import debrief_service

router = APIRouter(prefix="/api/debrief", tags=["debrief"])


@router.get("", response_model=DebriefResponse)
def get_debrief(
    day: Optional[date] = Query(None, description="YYYY-MM-DD; defaults to today"),
    span: Literal["day", "week"] = "day",
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        return debrief_service.debrief(db, current_user, day, span)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

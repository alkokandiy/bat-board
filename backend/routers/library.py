"""Library REST endpoints. Thin handlers only — the rules live in the service.

Every write goes through `library_service`, which is also what Alfred's tools
call. The web API and Alfred must never be two implementations of one rule.
"""

from typing import List, Optional

from fastapi import (APIRouter, Depends, File, Form, HTTPException, Request,
                     UploadFile, status)
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db, limiter
from schemas.library import (LinkHabit, MaterialCreate, MaterialHabit,
                             MaterialResponse, MaterialUpdate,
                             NewHabitForMaterial)
from services import (attachment_service, habit_quantity, library_service,
                      object_store)

router = APIRouter(prefix="/api/library", tags=["library"])


def _response(db: Session, user: models.BatAccount,
              material: models.BatMaterial) -> MaterialResponse:
    state = library_service.progress(db, user, material)
    habit = material.habit
    cover = material.cover
    return MaterialResponse(
        id=material.id, title=material.title, kind=material.kind,
        author=material.author, unit=material.unit,
        total=habit_quantity.from_milli(material.total_milli),
        opening=habit_quantity.from_milli(material.opening_milli),
        done=habit_quantity.from_milli(state["done_milli"]),
        remaining=habit_quantity.from_milli(state["remaining_milli"]),
        percent=state["percent"], finished=state["finished"],
        archived=bool(material.archived),
        habit=(MaterialHabit(
            id=habit.id, name=habit.name,
            goal=habit_quantity.from_milli(habit.goal_milli),
            unit=habit.unit, linked_on=habit.material_linked_on,
            streak=int(habit.streak or 0)) if habit else None),
        cover_url=(f"/api/attachments/{cover.id}/file" if cover else None),
        created_at=material.created_at,
    )


@router.get("/materials", response_model=List[MaterialResponse])
def list_materials(
    include_archived: bool = False,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return [_response(db, current_user, m) for m in
            library_service.list_materials(db, current_user, include_archived)]


@router.post("/materials", response_model=MaterialResponse,
             status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute")
def create_material(
    request: Request,
    payload: MaterialCreate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        material = library_service.create_material(
            db, current_user, title=payload.title, unit=payload.unit,
            kind=payload.kind, author=payload.author,
            total=payload.total, opening=payload.opening)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)


_UNSET = object()


@router.patch("/materials/{material_id}", response_model=MaterialResponse)
@limiter.limit("60/minute")
def update_material(
    request: Request,
    material_id: int,
    payload: MaterialUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    sent = payload.model_dump(exclude_unset=True)

    def pick(field):
        # Absent means "leave it"; an explicit null means "clear it". A length
        # genuinely can be cleared — a course that turned out to be open-ended.
        return sent[field] if field in sent else library_service._KEEP

    try:
        material = library_service.update_material(
            db, current_user, material_id,
            title=pick("title"), kind=pick("kind"), author=pick("author"),
            unit=pick("unit"), total=pick("total"), opening=pick("opening"),
            archived=pick("archived"))
    except library_service.LibraryError as exc:
        raise HTTPException(
            status_code=404 if "No such" in str(exc) else 400, detail=str(exc))
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)


@router.delete("/materials/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("30/minute")
def delete_material(
    request: Request,
    material_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        library_service.delete_material(db, current_user, material_id)
    except library_service.LibraryError as exc:
        raise HTTPException(
            status_code=404 if "No such" in str(exc) else 400, detail=str(exc))
    db.commit()
    return None


@router.put("/materials/{material_id}/habit", response_model=MaterialResponse)
@limiter.limit("60/minute")
def link_habit(
    request: Request,
    material_id: int,
    payload: LinkHabit,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        material = library_service.link_habit(
            db, current_user, material_id, payload.habit_id)
    except library_service.LibraryError as exc:
        raise HTTPException(
            status_code=404 if "No such" in str(exc) else 400, detail=str(exc))
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)


@router.post("/materials/{material_id}/habit", response_model=MaterialResponse,
             status_code=status.HTTP_201_CREATED)
@limiter.limit("60/minute")
def create_habit_for_material(
    request: Request,
    material_id: int,
    payload: NewHabitForMaterial,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Make a habit for this material and link it, in one transaction.

    One call on purpose: done as two from the screen, a failed link would
    leave a stray habit behind that the person never asked for.
    """
    try:
        material = library_service.create_habit_for(
            db, current_user, material_id,
            name=payload.name, goal=payload.goal, frequency=payload.frequency,
            step=payload.step, entry_mode=payload.entry_mode, cue=payload.cue,
            minimum_viable=payload.minimum_viable, weekdays=payload.weekdays,
            day_of_month=payload.day_of_month,
            interval_days=payload.interval_days,
            times_per_period=payload.times_per_period,
            target_date=payload.target_date)
    except library_service.LibraryError as exc:
        raise HTTPException(
            status_code=404 if "No such" in str(exc) else 400, detail=str(exc))
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)


@router.delete("/materials/{material_id}/habit", response_model=MaterialResponse)
@limiter.limit("60/minute")
def unlink_habit(
    request: Request,
    material_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        material = library_service.unlink_habit(db, current_user, material_id)
    except library_service.LibraryError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)


@router.post("/materials/{material_id}/cover", response_model=MaterialResponse)
@limiter.limit("20/minute")
async def set_cover(
    request: Request,
    material_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """A picture of it. Optional everywhere — the card draws its own otherwise.

    A material whose cover failed to upload is still a material. The record
    must never depend on a bucket being configured.
    """
    material = library_service.get_material(db, current_user, material_id)
    if material is None:
        raise HTTPException(status_code=404, detail="No such thing in the library")

    data = await file.read()
    try:
        row = attachment_service.attach(
            db, current_user, data=data,
            content_type=(file.content_type or "").lower(),
            original_name=file.filename)
    except object_store.StorageNotConfigured:
        raise HTTPException(status_code=503,
                            detail="Pictures are not set up on this server")
    except object_store.StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except attachment_service.AttachmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # One cover per material: the new one replaces the old rather than
    # stacking pictures nobody asked to keep.
    previous = material.cover
    if previous is not None:
        attachment_service.remove(db, current_user, previous.id)
    row.material_id = material.id
    db.commit()
    db.refresh(material)
    return _response(db, current_user, material)

"""In-app Alfred chat with session support.

Thin handler — the same run_turn() brain as Telegram, resolved to the JWT
user instead of a chat_id. Memory, confirmation gate, and usage cap are
shared (same tables, same user). Each surface (web vs Telegram) tracks its
own "currently active" session independently."""

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models
from dependencies import get_current_active_user, get_db, limiter
from schemas.alfred import (AlfredActionOut, AlfredSettings, AlfredSettingsUpdate,
                            AlfredUndoOut, RegularWorkOut, WorkAgain, WorkBoard, WorkOut, WorkRequest)
from services import (alfred_actions, alfred_agent, alfred_jobs, alfred_memory_reviewer,
                      alfred_worker, autopilot,
                      provider_config_service)
from services.timezones import local_today


class ProviderKeyRequest(BaseModel):
    provider: str = Field(..., min_length=1, max_length=32)
    model_name: str = Field(..., min_length=1, max_length=128)
    api_key: str = Field(..., min_length=1, max_length=512)

logger = structlog.get_logger()

router = APIRouter(tags=["alfred"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: int


class CreateSessionRequest(BaseModel):
    title: str = "New conversation"


class RenameSessionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=alfred_agent.SESSION_TITLE_MAX)


class ResetAlfredRequest(BaseModel):
    erase_memory: bool = False


@router.post("/api/alfred/chat")
@limiter.limit("20/minute")
async def alfred_chat(
    request: Request,
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    # Verify session ownership
    session = (
        db.query(models.BatAlfredSession)
        .filter_by(id=payload.session_id, owner_id=current_user.id)
        .first()
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    try:
        reply = await alfred_agent.run_turn(db, current_user, payload.message, session_id=payload.session_id)
    except Exception as exc:
        logger.error("alfred_chat_failed", error_type=type(exc).__name__, error=str(exc))
        reply = alfred_agent.SNAG_REPLY
    # Memory review runs after the reply is sent — never on quota/setup/failure
    # short-circuits, which need no review and no extra spend.
    if alfred_agent.worth_reviewing(reply):
        alfred_memory_reviewer.schedule_memory_review(
            background_tasks, current_user.id, payload.message, reply
        )
    return {"reply": reply}


@router.get("/api/alfred/sessions")
def list_sessions(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    sessions = (
        db.query(models.BatAlfredSession)
        .filter_by(owner_id=current_user.id)
        .order_by(models.BatAlfredSession.updated_at.desc())
        .all()
    )
    return [{"id": s.id, "title": s.title, "updated_at": s.updated_at.isoformat()} for s in sessions]


@router.post("/api/alfred/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    payload: CreateSessionRequest,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    session = alfred_agent.create_session(db, current_user, payload.title)
    return {"id": session.id, "title": session.title}


@router.patch("/api/alfred/sessions/{session_id}")
def rename_session(
    session_id: int,
    payload: RenameSessionRequest,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not payload.title.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Title can't be empty")
    session = alfred_agent.rename_session(db, current_user, session_id, payload.title)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return {"id": session.id, "title": session.title, "updated_at": session.updated_at.isoformat()}


@router.delete("/api/alfred/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not alfred_agent.delete_session(db, current_user, session_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return None


@router.post("/api/alfred/reset")
@limiter.limit("5/minute")
def reset_alfred(
    request: Request,
    payload: ResetAlfredRequest,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Delete all of the caller's Alfred conversations (and optionally memory)."""
    return alfred_agent.reset_alfred(db, current_user, erase_memory=payload.erase_memory)


@router.get("/api/alfred/sessions/{session_id}/messages")
def get_session_messages(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    session = (
        db.query(models.BatAlfredSession)
        .filter_by(id=session_id, owner_id=current_user.id)
        .first()
    )
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    messages = (
        db.query(models.BatAlfredMessage)
        .filter_by(session_id=session_id)
        .order_by(models.BatAlfredMessage.created_at.asc(), models.BatAlfredMessage.id.asc())
        .all()
    )
    return [{"role": m.role, "content": m.content, "created_at": m.created_at.isoformat()} for m in messages]


@router.get("/api/alfred/provider")
def provider_status(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Status only — never the key."""
    return provider_config_service.get_config_status(db, current_user)


@router.post("/api/alfred/provider/test")
@limiter.limit("10/minute")
async def provider_test(
    request: Request,
    payload: ProviderKeyRequest,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Validate a key without saving. Returns {ok, message}."""
    ok, message = await provider_config_service.test_config(
        payload.provider, payload.model_name, payload.api_key
    )
    return {"ok": ok, "message": message}


@router.post("/api/alfred/provider")
@limiter.limit("10/minute")
async def provider_save(
    request: Request,
    payload: ProviderKeyRequest,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    """Test first; reject the save when the key doesn't work."""
    ok, message = await provider_config_service.test_config(
        payload.provider, payload.model_name, payload.api_key
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    try:
        row = provider_config_service.save_config(
            db, current_user, payload.provider, payload.model_name, payload.api_key
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"provider": row.provider, "model_name": row.model_name, "configured": True}


@router.delete("/api/alfred/provider")
def provider_delete(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    provider_config_service.delete_config(db, current_user)
    return {"provider": None, "model_name": None, "configured": False}


# --- how far he may go, and what he did -------------------------------------

def _settings_of(user: models.BatAccount) -> AlfredSettings:
    return AlfredSettings(check_ins=bool(user.nudges_enabled),
                          acts_alone=autopilot.acts_alone(user),
                          works_overnight=bool(user.alfred_overnight))


@router.get("/api/alfred/settings", response_model=AlfredSettings)
def get_alfred_settings(current_user: models.BatAccount = Depends(get_current_active_user)):
    return _settings_of(current_user)


@router.put("/api/alfred/settings", response_model=AlfredSettings)
def update_alfred_settings(
    payload: AlfredSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if payload.check_ins is not None:
        current_user.nudges_enabled = payload.check_ins
    if payload.acts_alone is not None:
        current_user.alfred_acts = payload.acts_alone
    if payload.works_overnight is not None:
        current_user.alfred_overnight = payload.works_overnight
    db.commit()
    return _settings_of(current_user)


@router.get("/api/alfred/actions", response_model=list[AlfredActionOut])
def list_alfred_actions(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    today = local_today(current_user)
    return [AlfredActionOut(id=r.id, said=alfred_actions.describe(r, today),
                            origin=r.origin, at=alfred_agent._as_aware(r.created_at),
                            undone=r.undone_at is not None)
            for r in alfred_actions.recent(db, current_user)]


@router.post("/api/alfred/actions/{action_id}/undo", response_model=AlfredUndoOut)
def undo_alfred_action(
    action_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    out = alfred_actions.undo(db, current_user, action_id)
    if not out["found"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action not found")
    return AlfredUndoOut(undone=out["undone"], left_alone=out["left_alone"])


# --- work he was given ------------------------------------------------------

def _work_out(job: models.BatAlfredJob) -> WorkOut:
    return WorkOut(id=job.id, title=job.title, status=job.status, summary=job.summary,
                   mission_id=job.mission_id,
                   # Until it is done this is the old version, not the result.
                   note_id=job.note_id if job.status == "done" else None)


@router.get("/api/alfred/work", response_model=WorkBoard)
def get_work(
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    return WorkBoard(
        doing=[_work_out(j) for j in alfred_jobs.active(db, current_user)
               if j.origin != "night" or j.mission_id is not None],
        ready=[_work_out(j) for j in alfred_jobs.finished(db, current_user, unseen=True)
               if j.origin != "night" or j.status == "done"],
        regular=[RegularWorkOut(id=s.id, title=s.title, days=alfred_jobs.day_words(s),
                                at=s.send_time)
                 for s in alfred_jobs.standing(db, current_user)])


@router.post("/api/alfred/work", response_model=WorkOut)
@limiter.limit("20/minute")
def start_work(
    request: Request,
    payload: WorkRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    try:
        job = alfred_jobs.start(db, current_user, title=payload.title,
                                instructions=payload.instructions,
                                mission_id=payload.mission_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    background_tasks.add_task(alfred_worker.run)
    return _work_out(job)


@router.post("/api/alfred/work/{job_id}/seen", status_code=status.HTTP_204_NO_CONTENT)
def work_seen(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if not alfred_jobs.seen(db, current_user, job_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work not found")


@router.post("/api/alfred/work/{job_id}/again", response_model=WorkOut)
@limiter.limit("20/minute")
def work_again(
    request: Request,
    job_id: int,
    payload: WorkAgain,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if alfred_jobs.get(db, current_user, job_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work not found")
    try:
        job = alfred_jobs.revise(db, current_user, job_id, payload.said)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    background_tasks.add_task(alfred_worker.run)
    return _work_out(job)


@router.post("/api/alfred/work/{job_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
def work_stop(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if alfred_jobs.get(db, current_user, job_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work not found")
    alfred_jobs.stop(db, current_user, job_id)


@router.delete("/api/alfred/work/regular/{regular_id}", status_code=status.HTTP_204_NO_CONTENT)
def regular_work_stop(
    regular_id: int,
    db: Session = Depends(get_db),
    current_user: models.BatAccount = Depends(get_current_active_user),
):
    if alfred_jobs.stop_standing(db, current_user, regular_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work not found")

from datetime import datetime, timezone
from pathlib import Path
import shutil
import uuid
from typing import Optional, List

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, sla_utils
from ..database import get_db
from ..department_mapping import DEPARTMENT_NAMES, department_for_category
from ..config import MAX_ACTIVE_CASES_PER_WORKER, UPLOAD_DIR
from ..guest_demo import upload_prefix_for
from ..security import get_current_user, require_roles
from ..worker_routing import (
    fill_queue_for_category,
    refresh_worker_status,
    worker_case_count,
)

router = APIRouter(prefix="/civic-issues", tags=["civic-issues"])

VALID_TRANSITIONS = {
    models.IssueStatus.OPEN.value: {
        models.IssueStatus.ASSIGNED.value,
        models.IssueStatus.REJECTED.value,
    },
    models.IssueStatus.ASSIGNED.value: {
        models.IssueStatus.IN_PROGRESS.value,
        models.IssueStatus.OPEN.value,
    },
    models.IssueStatus.IN_PROGRESS.value: {
        models.IssueStatus.AWAITING_VERIFICATION.value,
        models.IssueStatus.RESOLVED.value,
        models.IssueStatus.ASSIGNED.value,
    },
    models.IssueStatus.RESOLVED.value: set(),
    models.IssueStatus.REJECTED.value: set(),
    models.IssueStatus.AWAITING_VERIFICATION.value: {
        models.IssueStatus.RESOLVED.value,
        models.IssueStatus.DISPUTED.value,
    },
    models.IssueStatus.DISPUTED.value: {
        models.IssueStatus.REOPENED.value,
        models.IssueStatus.ASSIGNED.value,
    },
    models.IssueStatus.REOPENED.value: {
        models.IssueStatus.ASSIGNED.value,
        models.IssueStatus.IN_PROGRESS.value,
    },
}


def _sync_complaint_statuses(issue: models.CivicIssue) -> None:
    status_map = {
        models.IssueStatus.OPEN.value: models.ComplaintStatus.OPEN.value,
        models.IssueStatus.ASSIGNED.value: models.ComplaintStatus.ASSIGNED.value,
        models.IssueStatus.IN_PROGRESS.value: models.ComplaintStatus.IN_PROGRESS.value,
        models.IssueStatus.RESOLVED.value: models.ComplaintStatus.RESOLVED.value,
        models.IssueStatus.REJECTED.value: models.ComplaintStatus.REJECTED.value,
        models.IssueStatus.AWAITING_VERIFICATION.value: models.ComplaintStatus.AWAITING_VERIFICATION.value,
        models.IssueStatus.DISPUTED.value: models.ComplaintStatus.DISPUTED.value,
        models.IssueStatus.REOPENED.value: models.ComplaintStatus.REOPENED.value,
    }
    mapped = status_map.get(issue.status)
    if mapped is None:
        return
    for complaint in issue.complaints:
        complaint.status = mapped


def _touch_sla_states(issues, db: Session):
    changed = False
    for issue in issues:
        if issue.sla_record:
            before = issue.sla_record.state
            after = sla_utils.recompute_state(issue.sla_record)
            changed = changed or before != after
    if changed:
        db.commit()


def _load_issue(db: Session, issue_id: int):
    return (
        db.query(models.CivicIssue)
        .options(
            joinedload(models.CivicIssue.complaints).joinedload(models.Complaint.attachments),
            joinedload(models.CivicIssue.complaints).joinedload(models.Complaint.citizen),
            joinedload(models.CivicIssue.complaints).joinedload(models.Complaint.work_review),
            joinedload(models.CivicIssue.complaints).joinedload(models.Complaint.completion_evidence),
            joinedload(models.CivicIssue.field_work_evidence),
            joinedload(models.CivicIssue.completion_evidence),
            joinedload(models.CivicIssue.status_history),
            joinedload(models.CivicIssue.sla_record),
            joinedload(models.CivicIssue.activity_records),
            joinedload(models.CivicIssue.official_responses),
            joinedload(models.CivicIssue.responsibility_audit),
        )
        .filter(models.CivicIssue.id == issue_id)
        .first()
    )


@router.get("", response_model=List[schemas.CivicIssueSummary])
def list_civic_issues(
    q: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    priority_band: Optional[str] = None,
    min_score: Optional[int] = None,
    department: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    sla_utils.escalate_overdue(db)
    query = (
        db.query(models.CivicIssue)
        .options(joinedload(models.CivicIssue.sla_record))
        .outerjoin(models.CivicIssue.complaints)
        .outerjoin(models.Complaint.citizen)
    )

    if q:
        term = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.CivicIssue.issue_code.ilike(term),
                models.CivicIssue.representative_text.ilike(term),
                models.CivicIssue.location_text_raw.ilike(term),
                models.Complaint.complaint_code.ilike(term),
                models.Complaint.raw_text.ilike(term),
                models.User.name.ilike(term),
                models.User.email.ilike(term),
                models.User.phone.ilike(term),
            )
        )

    if category:
        query = query.filter(models.CivicIssue.category == category)
    if status:
        query = query.filter(models.CivicIssue.status == status)
    if priority_band:
        query = query.filter(models.CivicIssue.priority_band == priority_band)
    if min_score is not None:
        query = query.filter(models.CivicIssue.priority_score >= min_score)
    if department:
        if department not in DEPARTMENT_NAMES:
            raise HTTPException(400, "Unknown department")
        query = query.filter(models.CivicIssue.department == department)

    issues = (
        query.order_by(
            models.CivicIssue.priority_score.desc(),
            models.CivicIssue.created_at.asc(),
        )
        .all()
    )
    _touch_sla_states(issues, db)
    return issues


@router.get("/{issue_id}", response_model=schemas.CivicIssueOut)
def get_civic_issue(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    issue = _load_issue(db, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")

    if current_user.role == models.Role.CITIZEN.value:
        owns_issue = any(
            complaint.citizen_id == current_user.id for complaint in issue.complaints
        )
        if not owns_issue:
            raise HTTPException(403, "You can only view civic cases linked to your reports")
    elif current_user.role != models.Role.ADMIN.value:
        raise HTTPException(403, "You do not have access to this civic case.")

    if issue.sla_record:
        sla_utils.recompute_state(issue.sla_record)

    issue.status_history.sort(key=lambda history: history.changed_at)
    issue.responsibility_audit.sort(key=lambda record: record.created_at)
    issue.official_responses.sort(key=lambda response: response.created_at)
    issue.field_work_evidence.sort(key=lambda evidence: evidence.uploaded_at, reverse=True)
    issue.completion_evidence.sort(key=lambda evidence: evidence.uploaded_at, reverse=True)
    for complaint in issue.complaints:
        complaint.completion_evidence.sort(
            key=lambda evidence: evidence.uploaded_at, reverse=True
        )
    db.commit()
    response = schemas.CivicIssueOut.model_validate(issue)
    if current_user.role == models.Role.CITIZEN.value:
        owned_ids = {
            complaint.id
            for complaint in issue.complaints
            if complaint.citizen_id == current_user.id
        }
        response.complaints = [
            complaint for complaint in response.complaints
            if complaint.id in owned_ids
        ]
        response.completion_evidence = [
            evidence for evidence in response.completion_evidence
            if evidence.citizen_id == current_user.id
        ]
        response.assigned_to = None
        response.assignment_source = None
        response.assignment_note = None
        response.activity_records = []
        response.responsibility_audit = []
        response.official_responses = [
            item.model_copy(update={"author": "Government/Admin"})
            for item in response.official_responses
        ]
        response.status_history = [
            history.model_copy(update={"changed_by": "Government/Admin", "note": None})
            for history in response.status_history
        ]
        response.field_work_evidence = [
            evidence.model_copy(update={"officer_id": None, "note": None})
            for evidence in response.field_work_evidence
        ]
    return response


@router.patch("/{issue_id}/responsibility", response_model=schemas.CivicIssueOut)
def decide_responsibility(
    issue_id: int,
    payload: schemas.ResponsibilityDecisionRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = _load_issue(db, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")
    previous = dict(issue.responsibility_result or {})
    previous_authority = previous.get("authority") or previous.get("suggested_authority")
    previous_department = previous.get("department") or previous.get("suggested_department")

    updated = dict(previous)
    existing_coord = dict(previous.get("authority_coordination") or {})
    coord_status = payload.coordination_status or existing_coord.get("status") or "not_contacted"
    is_sim = bool(issue.is_simulated or previous.get("simulated") or db.info.get("scope") == "guest_demo")
    coord_note = payload.coordination_note or existing_coord.get("note")
    if is_sim and coord_status != "not_contacted" and not coord_note:
        coord_note = "Simulated workflow record only — no real government authority was contacted."
    updated.update({
        "responsible_organization": payload.authority,
        "authority": payload.authority,
        "suggested_authority": payload.authority,
        "department": payload.department,
        "suggested_department": payload.department,
        "geographic_jurisdiction": payload.jurisdiction,
        "service_area": payload.service_area,
        "local_office": payload.local_office,
        "supervising_authority": payload.supervising_authority,
        "official_contact": payload.official_contact,
        "official": None,
        "decision": payload.decision,
        "decision_reason": payload.reason,
        "suggestion_reason": previous.get("reason"),
        "reason": payload.reason,
        "status": "verified",
        "verification_status": "Verified by administrator (simulated)" if is_sim else "Verified by administrator",
        "confidence": 1.0,
        "manual_review_required": False,
        "data_source": payload.source,
        "source_reference": [{
            "organization": payload.authority,
            "title": payload.source,
            "url": payload.source_url,
            "verification": "administrator_review",
            "last_verified_date": (
                payload.last_verified_date.isoformat()
                if payload.last_verified_date
                else None
            ),
            "used_for_match": True,
        }],
        "last_verified_date": (
            payload.last_verified_date.isoformat()
            if payload.last_verified_date
            else None
        ),
        "misrouting_warning": bool(
            issue.department
            and payload.department.casefold() != issue.department.casefold()
        ),
        "authority_coordination": {
            "status": coord_status,
            "updated_at": datetime.now(timezone.utc).isoformat() if payload.coordination_status else existing_coord.get("updated_at"),
            "note": coord_note,
            "simulated": is_sim,
        },
    })
    issue.responsibility_result = updated
    db.add(models.ResponsibilityDecisionAudit(
        civic_issue_id=issue.id,
        actor_id=current_user.id,
        actor=current_user.name,
        decision=payload.decision,
        previous_authority=previous_authority,
        authority=payload.authority,
        previous_department=previous_department,
        department=payload.department,
        reason=payload.reason,
        previous_result=previous or None,
        new_result=updated,
    ))
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Responsibility confirmed" if payload.decision == "confirm" else "Responsibility overridden",
        previous_value=f"{previous_authority or 'Unassigned'} / {previous_department or 'Unassigned'}",
        new_value=f"{payload.authority} / {payload.department} ({coord_status.replace('_', ' ')})",
        actor=current_user.name,
        reason=payload.reason,
    ))
    db.commit()
    return _load_issue(db, issue_id)


@router.post("/{issue_id}/research-responsibility", response_model=schemas.CivicIssueOut)
def research_issue_responsibility(
    issue_id: int,
    live_web: bool = True,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = _load_issue(db, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")

    from ..responsibility import assess_responsibility, responsibility_matches_department

    previous = dict(issue.responsibility_result or {})
    descriptions = " ".join(c.raw_text for c in issue.complaints if c.raw_text) or issue.representative_text
    assessed = assess_responsibility(
        issue.latitude,
        issue.longitude,
        issue.category,
        issue.location_text_raw,
        demo=bool(issue.is_simulated or db.info.get("scope") == "guest_demo"),
        description=descriptions,
        live_research=live_web,
    )
    if previous.get("authority_coordination"):
        assessed["authority_coordination"] = previous["authority_coordination"]
    assessed["misrouting_warning"] = bool(
        assessed.get("suggested_department")
        and not responsibility_matches_department(assessed, issue.department)
    )
    issue.responsibility_result = assessed
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Responsibility re-assessed",
        previous_value=previous.get("responsible_organization") or previous.get("suggested_authority") or "Unassigned",
        new_value=assessed.get("responsible_organization") or assessed.get("suggested_authority") or "Needs manual review",
        actor=current_user.name,
        reason="Re-analyzed via Bengaluru Authority Knowledge Base" + (" with live source check." if live_web else "."),
    ))
    db.commit()
    return _load_issue(db, issue_id)


@router.patch("/{issue_id}/status", response_model=schemas.CivicIssueOut)
def update_status(
    issue_id: int,
    payload: schemas.StatusUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(
        require_roles(models.Role.ADMIN.value)
    ),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")

    new_status = payload.status
    if new_status not in VALID_TRANSITIONS:
        raise HTTPException(400, f"Unknown status '{new_status}'")
    if new_status != issue.status and new_status not in VALID_TRANSITIONS[issue.status]:
        raise HTTPException(400, f"Cannot move issue from '{issue.status}' to '{new_status}'.")

    actor = current_user.name
    old_status = issue.status
    public_message = (payload.public_message or "").strip()
    if len(public_message) > 2000:
        raise HTTPException(422, "Citizen-facing updates must be 2000 characters or fewer.")
    if new_status == models.IssueStatus.AWAITING_VERIFICATION.value and not public_message:
        raise HTTPException(422, "Add a citizen-facing resolution report before requesting citizen confirmation.")
    if new_status == models.IssueStatus.RESOLVED.value and not public_message:
        raise HTTPException(422, "Add a citizen-facing resolution explanation before resolving this issue.")
    issue.status = new_status
    if new_status == models.IssueStatus.RESOLVED.value:
        issue.resolved_at = datetime.now(timezone.utc)
        if issue.sla_record:
            sla_utils.mark_resolved(issue.sla_record)
    elif old_status == models.IssueStatus.RESOLVED.value and new_status != old_status:
        issue.resolved_at = None
        if issue.sla_record:
            issue.sla_record.resolved_at = None
            sla_utils.recompute_state(issue.sla_record)

    db.add(
        models.StatusHistory(
            civic_issue_id=issue.id,
            from_status=old_status,
            to_status=new_status,
            changed_by=actor,
            note=None,
        )
    )
    db.add(
        models.ActivityRecord(
            civic_issue_id=issue.id,
            action="Admin status update",
            previous_value=old_status,
            new_value=new_status,
            actor=actor,
            reason=payload.note,
        )
    )
    if public_message:
        db.add(models.OfficialResponse(
            civic_issue_id=issue.id,
            author=actor,
            message=public_message,
        ))
    _sync_complaint_statuses(issue)
    if issue.assigned_to:
        worker = db.query(models.User).filter(
            models.User.role == models.Role.INTERNAL_STAFF.value,
            or_(models.User.name == issue.assigned_to, models.User.email == issue.assigned_to),
        ).first()
        if worker:
            refresh_worker_status(db, worker)
    if new_status in {models.IssueStatus.RESOLVED.value, models.IssueStatus.REJECTED.value}:
        fill_queue_for_category(db, issue.category)
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="status_change",
        title="Complaint status changed",
        message=f"{issue.issue_code} is now {new_status.replace('_', ' ')}.",
    )
    db.commit()
    return get_civic_issue(issue_id, db, current_user)


@router.post(
    "/{issue_id}/official-responses",
    response_model=schemas.OfficialResponseOut,
)
def add_official_response(
    issue_id: int,
    payload: schemas.OfficialResponseCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")
    response = models.OfficialResponse(
        civic_issue_id=issue.id,
        author=current_user.name,
        message=payload.message,
    )
    db.add(response)
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="official_response",
        title="Official response",
        message=f"An update was posted for {issue.issue_code}.",
    )
    db.commit()
    db.refresh(response)
    return response


@router.post(
    "/{issue_id}/work-evidence",
    response_model=schemas.FieldWorkEvidenceOut,
)
def upload_admin_work_evidence(
    issue_id: int,
    latitude: float = Form(...),
    longitude: float = Form(...),
    capture_mode: str = Form(...),
    evidence_phase: str = Form("after"),
    note: Optional[str] = Form(None),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")
    if issue.status not in {
        models.IssueStatus.ASSIGNED.value,
        models.IssueStatus.IN_PROGRESS.value,
        models.IssueStatus.REOPENED.value,
    }:
        raise HTTPException(400, "Work evidence can only be attached to an assigned, in-progress, or reopened issue.")
    if capture_mode not in {"live_camera", "admin_upload"}:
        raise HTTPException(400, "Only live camera or administrator completion upload evidence is accepted.")
    if evidence_phase not in {"before", "after"}:
        raise HTTPException(400, "Evidence phase must be 'before' or 'after'.")
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise HTTPException(400, "Invalid geotag coordinates")
    if photo.content_type not in {"image/jpeg", "image/png", "image/webp", "image/jpg"}:
        raise HTTPException(400, f"Unsupported image type: {photo.content_type}")
    data = photo.file.read(8 * 1024 * 1024 + 1)
    photo.file.seek(0)
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(400, "Image must be 8 MB or smaller")
    try:
        with Image.open(photo.file) as image:
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(400, "The camera capture is not a valid image.") from exc
    finally:
        photo.file.seek(0)
    extension = Path(photo.filename or "").suffix.lower() or ".jpg"
    if extension not in {".jpg", ".jpeg", ".png", ".webp"}:
        extension = ".jpg"
    path = UPLOAD_DIR / f"{upload_prefix_for(db)}admin_live_{uuid.uuid4().hex}{extension}"
    with path.open("wb") as handle:
        shutil.copyfileobj(photo.file, handle)
    evidence = models.FieldWorkEvidence(
        civic_issue_id=issue.id,
        officer_id=current_user.id,
        file_path=str(path),
        content_type=photo.content_type,
        capture_mode=capture_mode,
        latitude=latitude,
        longitude=longitude,
        note=(note or "").strip() or None,
        evidence_phase=evidence_phase,
    )
    db.add(evidence)
    db.flush()
    if evidence_phase == "after":
        old_status = issue.status
        issue.status = models.IssueStatus.AWAITING_VERIFICATION.value
        db.add(models.StatusHistory(
            civic_issue_id=issue.id,
            from_status=old_status,
            to_status=issue.status,
            changed_by=current_user.name,
            note=None,
        ))
        db.add(models.ActivityRecord(
            civic_issue_id=issue.id,
            action="Resolution evidence submitted",
            previous_value=old_status,
            new_value=issue.status,
            actor=current_user.name,
            reason=(note or "").strip() or "Admin attached work evidence.",
        ))
        _sync_complaint_statuses(issue)
        from ..notifications import notify_issue_citizens
        notify_issue_citizens(
            db,
            issue,
            kind="resolution_submitted",
            title="Resolution submitted",
            message=f"{issue.issue_code} needs your verification.",
        )
    from .complaints import _process_pending_citizen_evidence
    _process_pending_citizen_evidence(db, issue, current_user.name)
    db.commit()
    db.refresh(evidence)
    return evidence


@router.patch("/{issue_id}/deadline", response_model=schemas.CivicIssueOut)
def update_deadline(
    issue_id: int,
    payload: schemas.DeadlineUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")
    if issue.status in {models.IssueStatus.RESOLVED.value, models.IssueStatus.REJECTED.value}:
        raise HTTPException(400, "Resolved or rejected cases cannot receive a new active deadline.")
    due_at = payload.due_at
    if due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=timezone.utc)
    sla_utils.update_deadline(
        db,
        issue,
        due_at,
        payload.reason,
        current_user.name,
    )
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="deadline_updated",
        title="Deadline updated",
        message=f"The resolution deadline is now {due_at.isoformat()}.",
    )
    db.commit()
    return get_civic_issue(issue_id, db, current_user)


@router.post("/escalate-overdue")
def escalate_overdue(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    count = sla_utils.escalate_overdue(db)
    return {"escalated_or_updated": count}


@router.post("/{issue_id}/reopen", response_model=schemas.CivicIssueOut)
def reopen_issue(
    issue_id: int,
    payload: schemas.ReopenIssueRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")
    if issue.status not in {
        models.IssueStatus.DISPUTED.value,
        models.IssueStatus.RESOLVED.value,
        models.IssueStatus.REJECTED.value,
        models.IssueStatus.AWAITING_VERIFICATION.value,
    }:
        raise HTTPException(400, "Only disputed or completed cases can be reopened.")

    old_status = issue.status
    issue.status = models.IssueStatus.REOPENED.value
    issue.resolved_at = None
    if issue.sla_record:
        issue.sla_record.resolved_at = None
        sla_utils.recompute_state(issue.sla_record)
    if payload.assigned_to:
        officer = (
            db.query(models.User)
            .filter(models.User.role == models.Role.INTERNAL_STAFF.value)
            .filter(or_(models.User.name == payload.assigned_to, models.User.email == payload.assigned_to))
            .first()
        )
        if officer is None:
            raise HTTPException(404, "Internal staff record not found")
        if officer.service_category != issue.category or not officer.is_active:
            raise HTTPException(400, "Internal staff must be active and assigned to this service category.")
        previous = issue.assigned_to
        issue.assigned_to = officer.name
        issue.assigned_at = datetime.now(timezone.utc)
        issue.assignment_source = "Admin reopening"
        issue.assignment_note = payload.reason.strip()
        issue.status = models.IssueStatus.ASSIGNED.value
        db.add(models.ActivityRecord(
            civic_issue_id=issue.id,
            action="Reassignment",
            previous_value=previous,
            new_value=officer.name,
            actor=current_user.name,
            reason=payload.reason.strip(),
        ))
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Complaint reopened",
        previous_value=old_status,
        new_value=issue.status,
        actor=current_user.name,
        reason=payload.reason.strip(),
    ))
    db.add(models.StatusHistory(
        civic_issue_id=issue.id,
        from_status=old_status,
        to_status=issue.status,
        changed_by=current_user.name,
        note=payload.reason.strip(),
    ))
    _sync_complaint_statuses(issue)
    db.commit()
    return get_civic_issue(issue_id, db, current_user)


@router.patch("/{issue_id}/assign", response_model=schemas.CivicIssueOut)
def assign_issue(
    issue_id: int,
    payload: schemas.AssignmentUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")

    canonical_department = department_for_category(issue.category)
    issue.department = canonical_department
    assigned_value = (payload.assigned_to or "").strip()
    if not assigned_value:
        raise HTTPException(400, "An internal staff record is required for assignment.")

    officer = (
        db.query(models.User)
        .filter(models.User.role == models.Role.INTERNAL_STAFF.value)
        .filter(or_(models.User.name == assigned_value, models.User.email == assigned_value))
        .first()
    )
    if officer is None:
        raise HTTPException(404, "Internal staff record not found")
    if not officer.is_active:
        raise HTTPException(400, "This internal staff record is inactive.")
    if officer.service_category != issue.category:
        raise HTTPException(400, "This staff record is not configured for the issue category.")

    if officer.name != issue.assigned_to:
        active_count = worker_case_count(db, officer)
        if active_count >= MAX_ACTIVE_CASES_PER_WORKER:
            raise HTTPException(409, "This worker is currently at capacity. Choose the other category worker or leave the case queued.")

    previous_assigned = issue.assigned_to
    issue.assigned_to = officer.name
    issue.department = canonical_department
    issue.assigned_at = datetime.now(timezone.utc)
    issue.assignment_source = "Admin Console"
    issue.assignment_note = f"Manually assigned by {current_user.name}."
    old_status = issue.status
    if issue.status == models.IssueStatus.OPEN.value:
        issue.status = models.IssueStatus.ASSIGNED.value
        db.add(
            models.StatusHistory(
                civic_issue_id=issue.id,
                from_status=old_status,
                to_status=issue.status,
                changed_by=current_user.name,
                note=f"Assigned to {officer.name} ({canonical_department}).",
            )
        )

    _sync_complaint_statuses(issue)
    if previous_assigned and previous_assigned != officer.name:
        previous = db.query(models.User).filter(
            models.User.role == models.Role.INTERNAL_STAFF.value,
            or_(models.User.name == previous_assigned, models.User.email == previous_assigned),
        ).first()
        if previous:
            refresh_worker_status(db, previous)
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Internal staff assigned",
        previous_value=previous_assigned,
        new_value=officer.name,
        actor=current_user.name,
        reason=payload.changed_by or "Manual assignment",
    ))
    refresh_worker_status(db, officer)
    from ..notifications import add_notification, notify_issue_citizens
    add_notification(
        db,
        recipient_id=officer.id,
        civic_issue_id=issue.id,
        kind="assignment",
        title="Complaint assigned",
        message=f"{issue.issue_code} was assigned to you.",
    )
    notify_issue_citizens(
        db,
        issue,
        kind="assignment",
        title="Complaint assigned",
        message=f"{issue.issue_code} has been assigned to internal staff.",
    )
    db.commit()
    return get_civic_issue(issue_id, db, current_user)


@router.patch(
    "/{issue_id}/completion-evidence/{evidence_id}/decision",
    response_model=schemas.CompletionEvidenceResponse,
)
def decide_completion_evidence(
    issue_id: int,
    evidence_id: int,
    payload: schemas.CompletionEvidenceDecision,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    issue = db.get(models.CivicIssue, issue_id)
    if not issue:
        raise HTTPException(404, "Civic issue not found")

    evidence = (
        db.query(models.CitizenCompletionEvidence)
        .filter(
            models.CitizenCompletionEvidence.id == evidence_id,
            models.CitizenCompletionEvidence.civic_issue_id == issue_id,
        )
        .first()
    )
    if not evidence:
        raise HTTPException(404, "Completion evidence not found")
    public_message = (payload.public_message or "").strip()
    if not public_message:
        raise HTTPException(422, "Add a citizen-facing explanation before deciding completion evidence.")

    was_auto_verified = evidence.verification_status == models.CompletionEvidenceStatus.VERIFIED.value
    now = datetime.now(timezone.utc)
    evidence.reviewed_by = current_user.name
    evidence.reviewed_at = now
    evidence.verification_note = (
        "Government/Admin confirmed this evidence. See the official response for details."
        if payload.approved
        else "Government/Admin rejected this evidence. See the official response for details."
    )
    db.add(models.OfficialResponse(
        civic_issue_id=issue.id,
        author=current_user.name,
        message=public_message,
    ))
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Completion evidence confirmed" if payload.approved else "Completion evidence rejected",
        previous_value=evidence.verification_status,
        new_value=models.CompletionEvidenceStatus.ADMIN_CONFIRMED.value if payload.approved else models.CompletionEvidenceStatus.REJECTED.value,
        actor=current_user.name,
        reason=payload.note,
    ))

    if payload.approved:
        evidence.verification_status = models.CompletionEvidenceStatus.ADMIN_CONFIRMED.value
        _sync_complaint_statuses(issue)
        if issue.status != models.IssueStatus.RESOLVED.value:
            old_status = issue.status
            issue.status = models.IssueStatus.RESOLVED.value
            issue.resolved_at = now
            db.add(
                models.StatusHistory(
                    civic_issue_id=issue.id,
                    from_status=old_status,
                    to_status=models.IssueStatus.RESOLVED.value,
                    changed_by=current_user.name,
                    note=None,
                )
            )
        if issue.sla_record:
            sla_utils.mark_resolved(issue.sla_record)
        _sync_complaint_statuses(issue)
    else:
        evidence.verification_status = models.CompletionEvidenceStatus.REJECTED.value
        if was_auto_verified and issue.status == models.IssueStatus.RESOLVED.value:
            old_status = issue.status
            issue.status = models.IssueStatus.IN_PROGRESS.value
            issue.resolved_at = None
            if issue.sla_record:
                issue.sla_record.resolved_at = None
                sla_utils.recompute_state(issue.sla_record)
            db.add(
                models.StatusHistory(
                    civic_issue_id=issue.id,
                    from_status=old_status,
                    to_status=models.IssueStatus.IN_PROGRESS.value,
                    changed_by=current_user.name,
                    note=None,
                )
            )
            _sync_complaint_statuses(issue)

    if issue.assigned_to:
        worker = db.query(models.User).filter(
            models.User.role == models.Role.INTERNAL_STAFF.value,
            or_(models.User.name == issue.assigned_to, models.User.email == issue.assigned_to),
        ).first()
        if worker:
            refresh_worker_status(db, worker)
    if issue.status in {models.IssueStatus.RESOLVED.value, models.IssueStatus.REJECTED.value}:
        fill_queue_for_category(db, issue.category)
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="resolution_evidence_decision",
        title="Resolution evidence reviewed",
        message=public_message,
    )
    db.commit()
    db.refresh(evidence)
    return schemas.CompletionEvidenceResponse(
        evidence=schemas.CompletionEvidenceOut.model_validate(evidence),
        issue_status=issue.status,
        admin_confirmation_pending=False,
    )

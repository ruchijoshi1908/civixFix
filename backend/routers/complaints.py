import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List

from fastapi import APIRouter, Depends, Form, UploadFile, File, HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas, sla_utils
from ..database import get_db
from ..guest_demo import upload_prefix_for
from ..config import UPLOAD_DIR
from ..ai.classifier import classifier
from ..ai.pipeline import run_triage
from ..ai.location import extract_location
from ..ai.image_analysis import analyze_image
from ..ai.evidence_matching import compare_evidence
from ..ai.duplicate import find_duplicates
from ..security import get_current_user, require_roles
from ..worker_routing import fill_queue_for_category, refresh_worker_status
from ..department_mapping import department_for_category
from ..responsibility import assess_responsibility, responsibility_matches_department

router = APIRouter(prefix="/complaints", tags=["complaints"])
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/jpg"}
MAX_IMAGE_SIZE = 8 * 1024 * 1024
MAX_REVIEW_LENGTH = 500


@router.post("/classify", response_model=schemas.ComplaintClassificationOut)
def classify_complaint(
    payload: schemas.ComplaintClassificationRequest,
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    result = classifier.classify(payload.raw_text, language_hint=payload.language)
    uncertain = result.confidence < 0.45
    return schemas.ComplaintClassificationOut(
        category=result.category,
        confidence=result.confidence,
        key_terms=result.key_terms,
        severity_hint=result.severity_hint,
        language_code=result.language_code,
        language_name=result.language_name,
        language_confidence=result.language_confidence,
        classification_method=result.classification_method,
        uncertain=uncertain,
        review_reason=(
            "AI confidence is below the review threshold. A human can review or correct this category."
            if uncertain
            else None
        ),
    )


@router.post("/duplicate-suggestions")
def duplicate_suggestions(
    payload: schemas.ComplaintClassificationRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    category = payload.category
    if category is None:
        category = classifier.classify(
            payload.raw_text,
            language_hint=payload.language,
        ).category
    valid_categories = {item.value for item in models.IssueCategory}
    if category not in valid_categories:
        raise HTTPException(422, "Choose a supported civic issue category.")

    candidates = [
        {
            "id": item.id,
            "complaint_code": item.complaint_code,
            "raw_text": item.raw_text,
            "category": item.category,
            "latitude": item.latitude,
            "longitude": item.longitude,
            "civic_issue_id": item.civic_issue_id,
        }
        for item in db.query(models.Complaint).filter(
            models.Complaint.category == category,
            models.Complaint.civic_issue_id.is_not(None),
        ).all()
    ]
    result = find_duplicates(
        payload.raw_text,
        category,
        payload.latitude,
        payload.longitude,
        candidates,
    )
    return {
        "category": category,
        "suggestions": [vars(match) for match in result.all_matches],
        "probable_duplicate": result.is_duplicate,
        "best_match": vars(result.best_match) if result.best_match else None,
    }


@router.post("/responsibility-assessment")
def responsibility_assessment(
    payload: schemas.ResponsibilityAssessmentRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    if payload.category not in {category.value for category in models.IssueCategory}:
        raise HTTPException(422, "Choose a supported civic issue category.")
    try:
        result = assess_responsibility(
            payload.latitude,
            payload.longitude,
            payload.category,
            payload.location,
            demo=db.info.get("scope") == "guest_demo",
            description=payload.description,
            infrastructure_type=payload.infrastructure_type,
            live_research=payload.live_research,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    result["misrouting_warning"] = bool(
        result.get("suggested_department")
        and not responsibility_matches_department(
            result, department_for_category(payload.category)
        )
    )
    return result


def _save_upload(file: UploadFile, prefix: str = "") -> str:
    ext = Path(file.filename or "").suffix.lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".jpg"
    fname = f"{prefix}{uuid.uuid4().hex}{ext}"
    dest = UPLOAD_DIR / fname
    with dest.open("wb") as handle:
        shutil.copyfileobj(file.file, handle)
    return str(dest)


def _validate_image_file(file: UploadFile) -> bytes:
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(400, f"Unsupported image type: {file.content_type}")
    data = file.file.read(MAX_IMAGE_SIZE + 1)
    file.file.seek(0)
    if len(data) > MAX_IMAGE_SIZE:
        raise HTTPException(400, "Image must be 8 MB or smaller")
    try:
        with Image.open(file.file) as image:
            image.verify()
    except (UnidentifiedImageError, OSError):
        file.file.seek(0)
        raise HTTPException(400, "The uploaded file is not a valid image.")
    finally:
        file.file.seek(0)
    return data


def _sync_issue_complaints(issue: models.CivicIssue) -> None:
    status_map = {
        models.IssueStatus.OPEN.value: models.ComplaintStatus.OPEN.value,
        models.IssueStatus.ASSIGNED.value: models.ComplaintStatus.ASSIGNED.value,
        models.IssueStatus.IN_PROGRESS.value: models.ComplaintStatus.IN_PROGRESS.value,
        models.IssueStatus.RESOLVED.value: models.ComplaintStatus.RESOLVED.value,
        models.IssueStatus.REJECTED.value: models.ComplaintStatus.REJECTED.value,
    }
    mapped = status_map.get(issue.status)
    if mapped is None:
        return
    for complaint in issue.complaints:
        complaint.status = mapped


def _best_worker_evidence_match(
    db: Session,
    issue: models.CivicIssue,
    citizen_path: str,
    citizen_latitude: float,
    citizen_longitude: float,
):
    evidences = (
        db.query(models.FieldWorkEvidence)
        .filter(
            models.FieldWorkEvidence.civic_issue_id == issue.id,
            models.FieldWorkEvidence.evidence_phase == "after",
        )
        .order_by(models.FieldWorkEvidence.uploaded_at.desc())
        .all()
    )
    best = None
    for worker in evidences:
        result = compare_evidence(
            worker.file_path,
            worker.latitude,
            worker.longitude,
            citizen_path,
            citizen_latitude,
            citizen_longitude,
        )
        candidate = (result.verification_score, worker, result)
        if best is None or candidate[0] > best[0]:
            best = candidate
    return best


def _process_pending_citizen_evidence(
    db: Session,
    issue: models.CivicIssue,
    changed_by: str = "CivicFix Evidence Engine",
) -> None:
    pending = (
        db.query(models.CitizenCompletionEvidence)
        .filter(
            models.CitizenCompletionEvidence.civic_issue_id == issue.id,
            models.CitizenCompletionEvidence.verification_status.in_(
                [
                    models.CompletionEvidenceStatus.PENDING_WORKER_EVIDENCE.value,
                    models.CompletionEvidenceStatus.NEEDS_REVIEW.value,
                ]
            ),
        )
        .order_by(models.CitizenCompletionEvidence.uploaded_at.desc())
        .all()
    )

    for evidence in pending:
        best = _best_worker_evidence_match(
            db,
            issue,
            evidence.file_path,
            evidence.latitude,
            evidence.longitude,
        )
        if best is None:
            evidence.verification_status = models.CompletionEvidenceStatus.PENDING_WORKER_EVIDENCE.value
            evidence.verification_note = "Waiting for Government/Admin work evidence."
            continue

        _, worker, match = best
        evidence.matched_field_evidence_id = worker.id
        evidence.visual_similarity = match.visual_similarity
        evidence.location_distance_meters = match.location_distance_meters
        evidence.location_score = match.location_score
        evidence.verification_score = match.verification_score
        evidence.verification_status = match.status
        evidence.verification_note = match.note

        if match.status == models.CompletionEvidenceStatus.VERIFIED.value:
            if issue.status != models.IssueStatus.AWAITING_VERIFICATION.value:
                old_status = issue.status
                issue.status = models.IssueStatus.AWAITING_VERIFICATION.value
                db.add(models.StatusHistory(
                    civic_issue_id=issue.id,
                    from_status=old_status,
                    to_status=issue.status,
                    changed_by=changed_by,
                    note=None,
                ))
                db.add(models.ActivityRecord(
                    civic_issue_id=issue.id,
                    action="Completion evidence matched",
                    previous_value=old_status,
                    new_value=issue.status,
                    actor=changed_by,
                    reason="Evidence match is ready for Government/Admin review.",
                ))
                _sync_issue_complaints(issue)


def _load_complaint_for_response(db: Session, complaint_id: int):
    return (
        db.query(models.Complaint)
        .options(
            joinedload(models.Complaint.attachments),
            joinedload(models.Complaint.citizen),
            joinedload(models.Complaint.work_review),
            joinedload(models.Complaint.completion_evidence),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.official_responses),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.status_history),
        )
        .filter(models.Complaint.id == complaint_id)
        .first()
    )


@router.post("", response_model=schemas.ComplaintSubmitResponse)
def create_complaint(
    raw_text: str = Form(...),
    title: Optional[str] = Form(None),
    language: Optional[str] = Form(None),
    selected_category: Optional[str] = Form(None),
    citizen_name: Optional[str] = Form(None),
    citizen_phone: Optional[str] = Form(None),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
    location_text: Optional[str] = Form(None),
    photo_latitude: Optional[float] = Form(None),
    photo_longitude: Optional[float] = Form(None),
    photo_capture_mode: Optional[str] = Form("none"),
    image: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    # Direct unit callers do not run FastAPI's form dependency resolution.
    # Normalize FastAPI Form/File wrappers to their configured defaults.
    def _form_default(value):
        if type(value).__module__ == "fastapi.params" and hasattr(value, "default"):
            return value.default
        return value

    title = _form_default(title)
    language = _form_default(language)
    selected_category = _form_default(selected_category)
    citizen_name = _form_default(citizen_name)
    citizen_phone = _form_default(citizen_phone)
    latitude = _form_default(latitude)
    longitude = _form_default(longitude)
    location_text = _form_default(location_text)
    photo_latitude = _form_default(photo_latitude)
    photo_longitude = _form_default(photo_longitude)
    photo_capture_mode = _form_default(photo_capture_mode)
    image = _form_default(image)

    raw_text = raw_text.strip()
    clean_title = title.strip()[:160] if title and title.strip() else None
    if len(raw_text) < 8:
        raise HTTPException(400, "Please describe the issue in a bit more detail.")
    if selected_category is not None and selected_category not in {
        category.value for category in models.IssueCategory
    }:
        raise HTTPException(422, "Choose a supported civic issue category.")
    location_text = location_text.strip() if location_text else None
    if location_text and len(location_text) > 250:
        raise HTTPException(422, "Location must be 250 characters or fewer.")
    photo_capture_mode = photo_capture_mode or "none"
    demo_sample_upload = (
        db.info.get("scope") == "guest_demo"
        and photo_capture_mode == "demo_sample"
    )
    if image is None:
        if photo_capture_mode != "none" or photo_latitude is not None or photo_longitude is not None:
            raise HTTPException(400, "Photo details were supplied without a photo.")
    elif photo_capture_mode not in {"live_camera", "upload"} and not demo_sample_upload:
        raise HTTPException(400, "Choose a camera photo or a regular image upload.")
    if image is not None and photo_capture_mode == "live_camera" and (
        photo_latitude is None or photo_longitude is None
    ):
        raise HTTPException(400, "Live camera photos must include their capture location.")

    if (latitude is None) != (longitude is None):
        raise HTTPException(400, "Location coordinates must include both latitude and longitude.")
    if latitude is not None and longitude is not None:
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise HTTPException(400, "The supplied location coordinates are invalid.")
    elif not location_text:
        location = extract_location(f"{clean_title or ''} {raw_text}".strip())
        if not location.matched:
            raise HTTPException(
                400,
                "Location is required. Use 'Use my location', enter a place name, or mention a recognizable place in your report.",
            )

    is_demo_scope = db.info.get("scope") == "guest_demo"
    complaint = models.Complaint(
        citizen_id=current_user.id,
        title=clean_title,
        raw_text=raw_text,
        latitude=latitude,
        longitude=longitude,
        location_text_raw=location_text,
        is_simulated=is_demo_scope,
    )
    db.add(complaint)
    db.flush()
    triage = run_triage(
        db,
        complaint,
        language_hint=language,
        selected_category=selected_category,
    )
    issue = triage["issue"]
    if is_demo_scope:
        issue.is_simulated = True
    if issue.responsibility_result is None:
        try:
            responsibility = assess_responsibility(
                issue.latitude if issue.latitude is not None else latitude,
                issue.longitude if issue.longitude is not None else longitude,
                issue.category,
                issue.location_text_raw or location_text,
                demo=is_demo_scope,
                description=f"{clean_title or ''} {raw_text}".strip(),
            )
        except ValueError as exc:
            db.rollback()
            raise HTTPException(400, str(exc)) from exc
        responsibility["misrouting_warning"] = bool(
            responsibility.get("suggested_department")
            and not responsibility_matches_department(
                responsibility, issue.department
            )
        )
        issue.responsibility_result = responsibility
    from ..notifications import add_notification
    add_notification(
        db,
        recipient_id=current_user.id,
        civic_issue_id=triage["issue"].id,
        kind="complaint_submitted",
        title="Complaint submitted",
        message=f"Your report is recorded as {triage['issue'].issue_code}.",
    )

    if image is not None:
        _validate_image_file(image)
        saved_path = _save_upload(image, upload_prefix_for(db))
        analysis = analyze_image(saved_path, complaint.category or "other")
        if not analysis.relevant:
            Path(saved_path).unlink(missing_ok=True)
            db.rollback()
            raise HTTPException(
                422,
                analysis.rejection_reason or "Please upload a clear photo of the civic problem.",
            )

        if (photo_latitude is None) != (photo_longitude is None):
            Path(saved_path).unlink(missing_ok=True)
            db.rollback()
            raise HTTPException(400, "Photo coordinates must include both latitude and longitude.")
        if photo_latitude is not None and photo_longitude is not None:
            if not (-90 <= photo_latitude <= 90 and -180 <= photo_longitude <= 180):
                Path(saved_path).unlink(missing_ok=True)
                db.rollback()
                raise HTTPException(400, "The supplied photo coordinates are invalid.")
            if latitude is not None and longitude is not None:
                from ..ai.evidence_matching import haversine_meters
                photo_distance = haversine_meters(latitude, longitude, photo_latitude, photo_longitude)
                if photo_distance > 50:
                    Path(saved_path).unlink(missing_ok=True)
                    db.rollback()
                    raise HTTPException(400, f"Photo location is {round(photo_distance)} m away from the reported location. Please capture the civic evidence at the issue location.")

        attachment = models.Attachment(
            complaint_id=complaint.id,
            file_path=saved_path,
            content_type=image.content_type,
            latitude=photo_latitude,
            longitude=photo_longitude,
            capture_mode=photo_capture_mode,
            ai_tags=analysis.tags,
            ai_confidence=analysis.supporting_confidence,
            ai_notes=(
                f"brightness={analysis.brightness}, "
                f"edge_density={analysis.edge_density}, "
                f"color_variance={analysis.color_variance}, "
                f"document_score={analysis.document_score}, "
                f"face_dominance={analysis.face_dominance}, "
                f"civic_relevance={analysis.civic_relevance}"
            ),
        )
        db.add(attachment)
        db.flush()

    db.commit()
    complaint = _load_complaint_for_response(db, complaint.id)
    issue = triage["issue"]
    sla_record = triage["sla_record"]
    return schemas.ComplaintSubmitResponse(
        complaint=schemas.ComplaintOut.model_validate(complaint),
        predicted_category=triage.get("predicted_category"),
        civic_issue_code=issue.issue_code,
        civic_issue_id=issue.id,
        priority_score=issue.priority_score,
        priority_band=issue.priority_band,
        priority_breakdown=issue.priority_breakdown,
        duplicate_info=schemas.DuplicateInfoOut(**triage["duplicate_info"]),
        location_matched=triage["location_matched"],
        sla_due_at=sla_record.due_at,
        sla_target_hours=sla_record.target_hours,
        historical_context=triage.get("historical_context"),
        ai_explanation=triage.get("ai_explanation"),
        input_language=triage.get("input_language"),
        input_language_name=triage.get("input_language_name"),
        language_confidence=triage.get("language_confidence"),
        normalized_text=triage.get("normalized_text"),
        classification_method=triage.get("classification_method"),
        department=issue.department,
        assigned_to=issue.assigned_to,
        assignment_source=issue.assignment_source,
        assignment_note=issue.assignment_note,
        responsibility_result=issue.responsibility_result,
    )


@router.get("", response_model=List[schemas.ComplaintOut])
def list_complaints(
    category: Optional[str] = None,
    status: Optional[str] = None,
    civic_issue_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(
        require_roles(models.Role.ADMIN.value)
    ),
):
    query = db.query(models.Complaint).options(
        joinedload(models.Complaint.attachments),
        joinedload(models.Complaint.citizen),
        joinedload(models.Complaint.work_review),
        joinedload(models.Complaint.completion_evidence),
    )
    if category:
        query = query.filter(models.Complaint.category == category)
    if status:
        query = query.filter(models.Complaint.status == status)
    if civic_issue_id:
        query = query.filter(models.Complaint.civic_issue_id == civic_issue_id)
    return query.order_by(models.Complaint.created_at.desc()).all()


@router.get("/mine", response_model=List[schemas.ComplaintOut])
def list_my_complaints(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    return (
        db.query(models.Complaint)
        .options(
            joinedload(models.Complaint.attachments),
            joinedload(models.Complaint.citizen),
            joinedload(models.Complaint.work_review),
            joinedload(models.Complaint.completion_evidence),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.official_responses),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.status_history),
        )
        .filter(models.Complaint.citizen_id == current_user.id)
        .order_by(models.Complaint.created_at.desc())
        .all()
    )


@router.post("/{complaint_code}/support")
def support_complaint(
    complaint_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    complaint = (
        db.query(models.Complaint)
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if not complaint.civic_issue_id:
        raise HTTPException(400, "This report is not linked to a civic case.")

    existing = (
        db.query(models.CommunitySupport)
        .filter(
            models.CommunitySupport.civic_issue_id == complaint.civic_issue_id,
            models.CommunitySupport.citizen_id == current_user.id,
        )
        .first()
    )
    if existing is None:
        db.add(
            models.CommunitySupport(
                civic_issue_id=complaint.civic_issue_id,
                citizen_id=current_user.id,
            )
        )
    db.commit()
    count = (
        db.query(models.CommunitySupport)
        .filter(models.CommunitySupport.civic_issue_id == complaint.civic_issue_id)
        .count()
    )
    issue = db.get(models.CivicIssue, complaint.civic_issue_id)
    if issue:
        from ..ai.priority import compute_priority
        merged_complaints = (
            db.query(models.Complaint)
            .filter(models.Complaint.civic_issue_id == issue.id)
            .all()
        )
        max_severity = max(
            (item.severity_hint or 2 for item in merged_complaints),
            default=2,
        )
        location_importance = (
            issue.location.location_importance if issue.location else 0
        ) if issue.location_id else 0
        priority = compute_priority(
            severity_hint=max_severity,
            complaint_count=issue.complaint_count,
            location_importance=location_importance,
            created_at=issue.created_at,
            category=issue.category,
            community_support_count=count,
        )
        issue.priority_score = priority.total
        issue.priority_band = priority.band
        issue.priority_breakdown = priority.as_list()
        db.add(models.ActivityRecord(
            civic_issue_id=issue.id,
            action="Priority recalculated",
            previous_value=None,
            new_value=f"{priority.band} · {priority.total}",
            actor=current_user.name,
            reason="Community support added to the affected-population priority signal.",
        ))
    db.commit()
    return {"supported": True, "support_count": count}


@router.post("/{complaint_code}/verify-resolution", response_model=schemas.ComplaintOut)
def verify_resolution(
    complaint_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    complaint = (
        db.query(models.Complaint)
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if complaint.citizen_id != current_user.id:
        raise HTTPException(403, "You can only verify your own complaint.")
    issue = complaint.civic_issue
    if not issue or issue.status != models.IssueStatus.AWAITING_VERIFICATION.value:
        raise HTTPException(400, "This complaint is not awaiting citizen verification.")
    has_official_response = db.query(models.OfficialResponse.id).filter(
        models.OfficialResponse.civic_issue_id == issue.id
    ).first()
    if not has_official_response:
        raise HTTPException(400, "Wait for a Government/Admin response explaining the proposed resolution before verifying it.")

    old_status = issue.status
    issue.status = models.IssueStatus.RESOLVED.value
    issue.resolved_at = datetime.now(timezone.utc)
    if issue.sla_record:
        sla_utils.mark_resolved(issue.sla_record)
    db.add(models.StatusHistory(
        civic_issue_id=issue.id,
        from_status=old_status,
        to_status=issue.status,
        changed_by=current_user.name,
        note="Citizen verified the resolution.",
    ))
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Citizen verification",
        previous_value=old_status,
        new_value=issue.status,
        actor=current_user.name,
        reason="Citizen confirmed that the issue was resolved.",
    ))
    _sync_issue_complaints(issue)
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="resolution_verified",
        title="Resolution verified",
        message=f"{issue.issue_code} was verified as resolved.",
    )
    db.commit()
    refreshed = _load_complaint_for_response(db, complaint.id)
    return schemas.ComplaintOut.model_validate(refreshed)


@router.post("/{complaint_code}/dispute-resolution", response_model=schemas.ComplaintOut)
def dispute_resolution(
    complaint_code: str,
    payload: schemas.CitizenResolutionDecision,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    reason = (payload.reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(400, "Provide a dispute reason of at least 5 characters.")
    complaint = (
        db.query(models.Complaint)
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if complaint.citizen_id != current_user.id:
        raise HTTPException(403, "You can only dispute your own complaint.")
    issue = complaint.civic_issue
    if not issue or issue.status != models.IssueStatus.AWAITING_VERIFICATION.value:
        raise HTTPException(400, "This complaint is not awaiting citizen verification.")

    old_status = issue.status
    issue.status = models.IssueStatus.DISPUTED.value
    complaint.status = models.ComplaintStatus.DISPUTED.value
    db.add(models.StatusHistory(
        civic_issue_id=issue.id,
        from_status=old_status,
        to_status=issue.status,
        changed_by=current_user.name,
        note=reason,
    ))
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Citizen dispute",
        previous_value=old_status,
        new_value=issue.status,
        actor=current_user.name,
        reason=reason,
    ))
    _sync_issue_complaints(issue)
    from ..notifications import notify_issue_citizens
    notify_issue_citizens(
        db,
        issue,
        kind="resolution_disputed",
        title="Resolution disputed",
        message=f"{issue.issue_code} was disputed and requires admin review.",
    )
    db.commit()
    refreshed = _load_complaint_for_response(db, complaint.id)
    return schemas.ComplaintOut.model_validate(refreshed)


@router.patch("/{complaint_code}/ai-category-review", response_model=schemas.ComplaintOut)
def review_ai_category(
    complaint_code: str,
    payload: schemas.AiCategoryReviewCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    complaint = (
        db.query(models.Complaint)
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")

    previous_category = complaint.category
    corrected = payload.category != previous_category
    complaint.category = payload.category
    if corrected:
        complaint.category_correction = payload.category
    complaint.ai_review_status = "corrected" if corrected else "confirmed"
    complaint.ai_review_note = (payload.note or "").strip() or (
        "Admin confirmed the AI category."
        if not corrected
        else "Admin corrected the AI category."
    )
    complaint.ai_reviewed_by = current_user.name
    complaint.ai_reviewed_at = datetime.now(timezone.utc)
    db.add(models.ActivityRecord(
        civic_issue_id=complaint.civic_issue_id,
        action="Category corrected" if corrected else "AI category confirmed",
        previous_value=complaint.ai_predicted_category or previous_category,
        new_value=payload.category,
        actor=current_user.name,
        reason=(payload.note or "").strip() or "Administrator reviewed the AI category.",
    ))

    issue = complaint.civic_issue
    if issue and issue.complaint_count == 1:
        issue.category = payload.category
        issue.department = department_for_category(payload.category)
        issue.assignment_source = "Admin category review"
        issue.assignment_note = "Category updated after administrator review."

    db.commit()
    refreshed = _load_complaint_for_response(db, complaint.id)
    return schemas.ComplaintOut.model_validate(refreshed)


@router.post("/{complaint_code}/review", response_model=schemas.ComplaintOut)
def review_completed_work(
    complaint_code: str,
    payload: schemas.WorkReviewCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    complaint = (
        db.query(models.Complaint)
        .options(
            joinedload(models.Complaint.civic_issue),
            joinedload(models.Complaint.work_review),
        )
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if complaint.citizen_id != current_user.id:
        raise HTTPException(403, "You can only review your own complaint.")
    issue = complaint.civic_issue
    if not issue or issue.status != models.IssueStatus.RESOLVED.value:
        raise HTTPException(400, "You can review the ground work after this complaint is marked completed.")
    if complaint.work_review is not None:
        raise HTTPException(409, "You have already reviewed the completed work for this complaint.")

    evidence = (
        db.query(models.FieldWorkEvidence)
        .filter(models.FieldWorkEvidence.civic_issue_id == issue.id)
        .order_by(models.FieldWorkEvidence.uploaded_at.desc())
        .first()
    )
    review = models.WorkReview(
        complaint_id=complaint.id,
        civic_issue_id=issue.id,
        citizen_id=current_user.id,
        officer_id=evidence.officer_id if evidence else None,
        rating=payload.rating,
        review=payload.review,
    )
    db.add(review)
    db.commit()
    refreshed = _load_complaint_for_response(db, complaint.id)
    return schemas.ComplaintOut.model_validate(refreshed)


@router.post("/{complaint_code}/completion-evidence", response_model=schemas.CompletionEvidenceResponse)
def upload_citizen_completion_evidence(
    complaint_code: str,
    latitude: float = Form(...),
    longitude: float = Form(...),
    note: Optional[str] = Form(None),
    capture_mode: str = Form(...),
    photo: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.CITIZEN.value)),
):
    complaint = (
        db.query(models.Complaint)
        .options(joinedload(models.Complaint.civic_issue))
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if complaint.citizen_id != current_user.id:
        raise HTTPException(403, "You can only upload evidence for your own complaint.")
    if not complaint.civic_issue:
        raise HTTPException(400, "This complaint is not linked to an operational civic case yet.")
    if complaint.civic_issue.status == models.IssueStatus.REJECTED.value:
        raise HTTPException(400, "Evidence cannot be uploaded for a rejected civic case.")
    if complaint.civic_issue.status == models.IssueStatus.OPEN.value:
        raise HTTPException(400, "Wait until field work has been assigned before uploading an after-work confirmation photo.")
    if capture_mode != "live_camera":
        raise HTTPException(400, "CivicFix accepts only live camera photos for after-work evidence.")
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise HTTPException(400, "Invalid geotag coordinates")
    _validate_image_file(photo)

    saved_path = _save_upload(photo, prefix=f"{upload_prefix_for(db)}citizen_")
    evidence = models.CitizenCompletionEvidence(
        complaint_id=complaint.id,
        civic_issue_id=complaint.civic_issue.id,
        citizen_id=current_user.id,
        file_path=saved_path,
        content_type=photo.content_type,
        capture_mode=capture_mode,
        latitude=latitude,
        longitude=longitude,
    )
    # CitizenCompletionEvidence intentionally has no separate note column in the
    # data model; keep an audit-friendly verification note instead.
    if note and note.strip():
        evidence.verification_note = f"Citizen note: {note.strip()[:400]}"
    db.add(evidence)
    db.flush()

    issue = complaint.civic_issue
    best = _best_worker_evidence_match(
        db, issue, saved_path, latitude, longitude
    )
    admin_pending = False
    if best is None:
        evidence.verification_status = models.CompletionEvidenceStatus.PENDING_WORKER_EVIDENCE.value
        evidence.verification_note = "Citizen evidence saved. Waiting for Government/Admin work evidence."
    else:
        _, worker, match = best
        evidence.matched_field_evidence_id = worker.id
        evidence.visual_similarity = match.visual_similarity
        evidence.location_distance_meters = match.location_distance_meters
        evidence.location_score = match.location_score
        evidence.verification_score = match.verification_score
        evidence.verification_status = match.status
        evidence.verification_note = match.note
        if match.status == models.CompletionEvidenceStatus.VERIFIED.value:
            issue.status = models.IssueStatus.AWAITING_VERIFICATION.value
            _sync_issue_complaints(issue)
        else:
            admin_pending = True

    db.commit()
    db.refresh(evidence)
    return schemas.CompletionEvidenceResponse(
        evidence=schemas.CompletionEvidenceOut.model_validate(evidence),
        issue_status=issue.status,
        admin_confirmation_pending=admin_pending,
    )


@router.patch("/attachments/{attachment_id}/verify")
def verify_attachment(
    attachment_id: int,
    verified: bool = True,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(models.Role.ADMIN.value)),
):
    attachment = db.get(models.Attachment, attachment_id)
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    attachment.is_verified = verified
    db.commit()
    db.refresh(attachment)
    return {"id": attachment.id, "is_verified": attachment.is_verified}


@router.get("/{complaint_code}", response_model=schemas.ComplaintOut)
def get_complaint(
    complaint_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    complaint = (
        db.query(models.Complaint)
        .options(
            joinedload(models.Complaint.attachments),
            joinedload(models.Complaint.citizen),
            joinedload(models.Complaint.work_review),
            joinedload(models.Complaint.completion_evidence),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.official_responses),
            joinedload(models.Complaint.civic_issue).joinedload(models.CivicIssue.status_history),
        )
        .filter(models.Complaint.complaint_code == complaint_code)
        .first()
    )
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    if current_user.role == models.Role.CITIZEN.value and complaint.citizen_id != current_user.id:
        raise HTTPException(403, "You can only view your own complaints")
    if current_user.role not in {models.Role.CITIZEN.value, models.Role.ADMIN.value}:
        raise HTTPException(403, "You do not have access to this complaint.")
    return complaint


@router.post("/{complaint_code}/analyze", response_model=schemas.ComplaintOut)
def reanalyze_complaint(
    complaint_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(
        require_roles(models.Role.ADMIN.value)
    ),
):
    complaint = db.query(models.Complaint).filter(models.Complaint.complaint_code == complaint_code).first()
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    from ..ai.classifier import classifier

    result = classifier.classify(complaint.raw_text)
    previous_category = complaint.category
    if not complaint.ai_predicted_category:
        complaint.ai_predicted_category = result.category
        complaint.ai_category_confidence = result.confidence
        complaint.ai_category_terms = result.key_terms
    complaint.category = result.category
    complaint.category_confidence = result.confidence
    complaint.category_terms = result.key_terms
    complaint.severity_hint = result.severity_hint
    if complaint.civic_issue_id:
        db.add(models.ActivityRecord(
            civic_issue_id=complaint.civic_issue_id,
            action="Category corrected",
            previous_value=previous_category,
            new_value=result.category,
            actor=current_user.name,
            reason="Government/Admin reanalyzed the complaint.",
        ))
    loc = extract_location(complaint.raw_text)
    if loc.matched:
        complaint.location_text_raw = loc.place_name
        complaint.location_confidence = loc.confidence
        complaint.latitude = loc.latitude
        complaint.longitude = loc.longitude
    db.commit()
    refreshed = _load_complaint_for_response(db, complaint.id)
    return schemas.ComplaintOut.model_validate(refreshed)


@router.post("/{complaint_code}/find-duplicates")
def find_duplicates_endpoint(
    complaint_code: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(
        require_roles(models.Role.ADMIN.value)
    ),
):
    from ..ai.duplicate import find_duplicates

    complaint = db.query(models.Complaint).filter(models.Complaint.complaint_code == complaint_code).first()
    if not complaint:
        raise HTTPException(404, "Complaint not found")
    candidates = [
        {
            "id": c.id,
            "complaint_code": c.complaint_code,
            "raw_text": c.raw_text,
            "category": c.category,
            "latitude": c.latitude,
            "longitude": c.longitude,
            "civic_issue_id": c.civic_issue_id,
        }
        for c in db.query(models.Complaint).filter(models.Complaint.id != complaint.id).all()
        if c.civic_issue_id is not None
    ]
    result = find_duplicates(
        complaint.raw_text,
        complaint.category,
        complaint.latitude,
        complaint.longitude,
        candidates,
    )
    return {
        "is_duplicate": result.is_duplicate,
        "best_match": vars(result.best_match) if result.best_match else None,
        "all_matches": [vars(match) for match in result.all_matches],
    }

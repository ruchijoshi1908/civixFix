from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator


class RegisterRequest(BaseModel):
    name: str
    email: str
    phone: Optional[str] = None
    password: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Name must contain at least 2 characters")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or "." not in value.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters")
        return value


class LoginRequest(BaseModel):
    email: str
    password: str


class CitizenOtpRequest(BaseModel):
    phone: str
    name: Optional[str] = None
    email: Optional[str] = None
    language: Optional[str] = None


class CitizenOtpVerifyRequest(BaseModel):
    phone: str
    otp: str


class CitizenOtpRequestResponse(BaseModel):
    message: str
    expires_in_seconds: int
    retry_after_seconds: int
    demo_otp: Optional[str] = None
    is_new_user: bool
    delivery_mode: str = "demo"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: Optional[str]
    phone: Optional[str]
    role: str
    department: Optional[str]
    service_category: Optional[str] = None
    availability_status: Optional[str] = None
    is_active: bool = True


class AuthResponse(BaseModel):
    access_token: str
    token_type: str
    user: UserOut
    demo_mode: bool = False


class DemoSessionRequest(BaseModel):
    role: Literal["citizen", "admin"] = "citizen"


class ComplaintCreate(BaseModel):
    raw_text: str
    citizen_name: Optional[str] = "Anonymous Citizen"
    citizen_phone: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class ComplaintClassificationRequest(BaseModel):
    raw_text: str
    language: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    category: Optional[str] = None

    @field_validator("raw_text")
    @classmethod
    def validate_raw_text(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("Please describe the issue in at least 8 characters.")
        return value


class ResponsibilityAssessmentRequest(BaseModel):
    category: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location: Optional[str] = None
    description: Optional[str] = None
    infrastructure_type: Optional[str] = None
    live_research: bool = False


class ResponsibilityDecisionRequest(BaseModel):
    decision: Literal["confirm", "override"]
    authority: str
    department: str
    reason: str
    source: str
    jurisdiction: Optional[str] = None
    service_area: Optional[str] = None
    local_office: Optional[str] = None
    supervising_authority: Optional[str] = None
    official_contact: Optional[str] = None
    source_url: Optional[str] = None
    last_verified_date: Optional[date] = None
    coordination_status: Optional[Literal["not_contacted", "contacted", "notified", "assigned"]] = None
    coordination_note: Optional[str] = None

    @field_validator("authority", "department", "reason", "source")
    @classmethod
    def validate_decision_text(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Authority, department, and reason are required.")
        if len(value) > 500:
            raise ValueError("Decision fields must be 500 characters or fewer.")
        return value

    @field_validator("jurisdiction", "service_area", "local_office", "supervising_authority", "official_contact", "source_url", "coordination_note")
    @classmethod
    def clean_optional_decision_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 500:
            raise ValueError("Decision fields must be 500 characters or fewer.")
        return value or None


class ComplaintClassificationOut(BaseModel):
    category: str
    confidence: float
    key_terms: list[str]
    severity_hint: int
    language_code: str
    language_name: str
    language_confidence: float
    classification_method: str
    uncertain: bool = False
    review_reason: Optional[str] = None


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    file_path: str
    content_type: Optional[str]
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    capture_mode: Optional[str] = None
    ai_tags: list = []
    ai_confidence: Optional[float] = None
    ai_notes: Optional[str] = None
    is_verified: bool = False


class DuplicateInfoOut(BaseModel):
    is_duplicate: bool
    matched_complaint_code: Optional[str] = None
    similarity: Optional[float] = None
    shared_terms: List[str] = []
    civic_issue_code: Optional[str] = None
    all_matches: List[dict] = []


class AiCategoryReviewCreate(BaseModel):
    category: str
    note: Optional[str] = None

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        valid = {
            "pothole",
            "garbage",
            "streetlight",
            "drainage",
            "road_infrastructure",
            "water_supply",
            "other",
        }
        if value not in valid:
            raise ValueError("Choose a supported civic issue category.")
        return value


class WorkReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    complaint_id: int
    civic_issue_id: int
    citizen_id: int
    officer_id: Optional[int]
    rating: int
    review: Optional[str]
    created_at: datetime


class WorkReviewCreate(BaseModel):
    rating: int
    review: Optional[str] = None

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, value: int) -> int:
        if value < 1 or value > 5:
            raise ValueError("Rating must be between 1 and 5.")
        return value

    @field_validator("review")
    @classmethod
    def validate_review(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 500:
            raise ValueError("Review must be 500 characters or fewer.")
        return value or None


class FieldWorkEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    civic_issue_id: int
    officer_id: Optional[int]
    file_path: str
    content_type: Optional[str]
    capture_mode: str = "live_camera"
    latitude: float
    longitude: float
    note: Optional[str]
    uploaded_at: datetime
    evidence_phase: str = "after"


class CompletionEvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    complaint_id: int
    civic_issue_id: int
    citizen_id: int
    file_path: str
    content_type: Optional[str]
    capture_mode: str = "live_camera"
    latitude: float
    longitude: float
    uploaded_at: datetime
    matched_field_evidence_id: Optional[int]
    visual_similarity: Optional[float]
    location_distance_meters: Optional[float]
    location_score: Optional[float]
    verification_score: Optional[float]
    verification_status: str
    verification_note: Optional[str]
    reviewed_by: Optional[str]
    reviewed_at: Optional[datetime]


class CompletionEvidenceDecision(BaseModel):
    approved: bool
    note: Optional[str] = None
    public_message: Optional[str] = None

    @field_validator("note")
    @classmethod
    def validate_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 500:
            raise ValueError("Decision note must be 500 characters or fewer.")
        return value or None

    @field_validator("public_message")
    @classmethod
    def validate_public_message(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 2000:
            raise ValueError("Citizen-facing updates must be 2000 characters or fewer.")
        return value or None


class CompletionEvidenceResponse(BaseModel):
    evidence: CompletionEvidenceOut
    issue_status: str
    admin_confirmation_pending: bool = False


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    complaint_code: str
    title: Optional[str] = None
    raw_text: str
    citizen_name: Optional[str] = None
    citizen_email: Optional[str] = None
    citizen_phone: Optional[str] = None
    category: Optional[str]
    category_confidence: Optional[float]
    category_terms: list = []
    severity_hint: Optional[int] = None
    ai_predicted_category: Optional[str] = None
    ai_category_confidence: Optional[float] = None
    ai_category_terms: list = []
    ai_review_status: Optional[str] = None
    ai_review_note: Optional[str] = None
    ai_reviewed_by: Optional[str] = None
    ai_reviewed_at: Optional[datetime] = None
    category_correction: Optional[str] = None
    is_simulated: bool = False
    location_text_raw: Optional[str]
    location_confidence: Optional[float] = None
    latitude: Optional[float]
    longitude: Optional[float]
    status: str
    civic_issue_id: Optional[int]
    civic_issue_status: Optional[str] = None
    responsible_authority: Optional[str] = None
    responsible_department: Optional[str] = None
    responsibility_verification_status: Optional[str] = None
    responsibility_simulated: bool = False
    latest_update: Optional[str] = None
    latest_update_at: Optional[datetime] = None
    created_at: datetime
    attachments: List[AttachmentOut] = []
    review: Optional[WorkReviewOut] = None
    completion_evidence: List[CompletionEvidenceOut] = []

    @classmethod
    def model_validate(cls, obj, *args, **kwargs):
        if obj is not None and hasattr(obj, "citizen"):
            citizen = getattr(obj, "citizen", None)
            data = {
                "id": obj.id,
                "complaint_code": obj.complaint_code,
                "title": getattr(obj, "title", None),
                "raw_text": obj.raw_text,
                "citizen_name": citizen.name if citizen is not None else None,
                "citizen_email": citizen.email if citizen is not None else None,
                "citizen_phone": citizen.phone if citizen is not None else None,
                "category": obj.category,
                "category_confidence": obj.category_confidence,
                "category_terms": obj.category_terms or [],
                "severity_hint": obj.severity_hint,
                "ai_predicted_category": getattr(obj, "ai_predicted_category", None),
                "ai_category_confidence": getattr(obj, "ai_category_confidence", None),
                "ai_category_terms": getattr(obj, "ai_category_terms", []) or [],
                "ai_review_status": getattr(obj, "ai_review_status", None),
                "ai_review_note": getattr(obj, "ai_review_note", None),
                "ai_reviewed_by": getattr(obj, "ai_reviewed_by", None),
                "ai_reviewed_at": getattr(obj, "ai_reviewed_at", None),
                "category_correction": getattr(obj, "category_correction", None),
                "is_simulated": bool(getattr(obj, "is_simulated", False)),
                "location_text_raw": obj.location_text_raw,
                "location_confidence": obj.location_confidence,
                "latitude": obj.latitude,
                "longitude": obj.longitude,
                "status": obj.status,
                "civic_issue_id": obj.civic_issue_id,
                "civic_issue_status": getattr(obj, "civic_issue_status", None),
                "responsible_authority": getattr(obj, "responsible_authority", None),
                "responsible_department": getattr(obj, "responsible_department", None),
                "responsibility_verification_status": getattr(obj, "responsibility_verification_status", None),
                "responsibility_simulated": bool(getattr(obj, "responsibility_simulated", False)),
                "latest_update": getattr(obj, "latest_update", None),
                "latest_update_at": getattr(obj, "latest_update_at", None),
                "created_at": obj.created_at,
                "attachments": getattr(obj, "attachments", []) or [],
                "review": getattr(obj, "work_review", None),
                "completion_evidence": getattr(obj, "completion_evidence", []) or [],
            }
            return super().model_validate(data, *args, **kwargs)
        return super().model_validate(obj, *args, **kwargs)


class ComplaintSubmitResponse(BaseModel):
    complaint: ComplaintOut
    predicted_category: Optional[str] = None
    civic_issue_code: str
    civic_issue_id: int
    priority_score: int
    priority_band: str
    priority_breakdown: list
    duplicate_info: DuplicateInfoOut
    location_matched: bool
    sla_due_at: Optional[datetime]
    sla_target_hours: Optional[int]
    historical_context: Optional[dict] = None
    ai_explanation: Optional[str] = None
    input_language: Optional[str] = None
    input_language_name: Optional[str] = None
    language_confidence: Optional[float] = None
    normalized_text: Optional[str] = None
    classification_method: Optional[str] = None
    department: Optional[str] = None
    assigned_to: Optional[str] = None
    assignment_source: Optional[str] = None
    assignment_note: Optional[str] = None
    responsibility_result: Optional[dict] = None


class StatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    from_status: Optional[str]
    to_status: str
    changed_by: Optional[str]
    note: Optional[str]
    changed_at: datetime


class SLAOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    target_hours: int
    due_at: datetime
    resolved_at: Optional[datetime]
    state: str
    deadline_updated_at: Optional[datetime] = None
    deadline_update_reason: Optional[str] = None
    escalation_level: int = 0
    escalated_at: Optional[datetime] = None
    escalation_reason: Optional[str] = None


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    civic_issue_id: Optional[int] = None
    kind: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


class ActivityRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: str
    previous_value: Optional[str] = None
    new_value: Optional[str] = None
    actor: str
    reason: Optional[str] = None
    created_at: datetime


class OfficialResponseCreate(BaseModel):
    message: str

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("An official response is required.")
        if len(value) > 2000:
            raise ValueError("Official responses must be 2000 characters or fewer.")
        return value


class OfficialResponseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: str
    message: str
    created_at: datetime


class ResponsibilityDecisionAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    actor_id: Optional[int]
    actor: str
    decision: str
    previous_authority: Optional[str]
    authority: str
    previous_department: Optional[str]
    department: str
    reason: str
    previous_result: Optional[dict] = None
    new_result: Optional[dict] = None
    created_at: datetime


class CivicIssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    issue_code: str
    category: str
    representative_text: str
    location_text_raw: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    priority_score: int
    priority_band: str
    priority_breakdown: list = []
    status: str
    assigned_to: Optional[str]
    department: Optional[str]
    assigned_at: Optional[datetime] = None
    assignment_source: Optional[str] = None
    assignment_note: Optional[str] = None
    complaint_count: int
    is_simulated: bool = False
    community_support_count: int = 0
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime]
    complaints: List[ComplaintOut] = []
    field_work_evidence: List[FieldWorkEvidenceOut] = []
    completion_evidence: List[CompletionEvidenceOut] = []
    status_history: List[StatusHistoryOut] = []
    sla_record: Optional[SLAOut] = None
    escalation_level: int = 0
    escalated_at: Optional[datetime] = None
    escalation_reason: Optional[str] = None
    activity_records: List[ActivityRecordOut] = []
    official_responses: List[OfficialResponseOut] = []
    responsibility_result: Optional[dict] = None
    responsibility_audit: List[ResponsibilityDecisionAuditOut] = []


class CivicIssueSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    issue_code: str
    category: str
    representative_text: str
    location_text_raw: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    priority_score: int
    priority_band: str
    status: str
    is_simulated: bool = False
    department: Optional[str]
    assigned_to: Optional[str] = None
    assignment_source: Optional[str] = None
    assignment_note: Optional[str] = None
    responsibility_result: Optional[dict] = None
    complaint_count: int
    community_support_count: int = 0
    created_at: datetime
    sla_record: Optional[SLAOut] = None


class StatusUpdate(BaseModel):
    status: str
    changed_by: Optional[str] = "Admin"
    note: Optional[str] = None
    public_message: Optional[str] = None


class DeadlineUpdate(BaseModel):
    due_at: datetime
    reason: str

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("Provide a reason of at least 5 characters.")
        return value


class CitizenResolutionDecision(BaseModel):
    reason: Optional[str] = None


class ReopenIssueRequest(BaseModel):
    reason: str
    assigned_to: Optional[str] = None

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("Provide a reason of at least 5 characters.")
        return value


class AssignmentUpdate(BaseModel):
    assigned_to: str
    department: Optional[str] = None
    changed_by: Optional[str] = "Admin"


class DashboardMetrics(BaseModel):
    total_complaints: int
    total_civic_issues: int
    open_issues: int
    critical_issues: int
    high_issues: int
    resolved_issues: int
    duplicates_consolidated: int
    sla_within: int
    sla_at_risk: int
    sla_breached: int
    sla_compliance_pct: float
    avg_resolution_hours: Optional[float]
    by_category: dict
    by_status: dict
    by_department: dict = {}


class MapPoint(BaseModel):
    id: int
    issue_code: str
    category: str
    latitude: float
    longitude: float
    priority_band: str
    priority_score: int
    status: str
    complaint_count: int
    location_name: Optional[str]


class WorkerRosterOut(BaseModel):
    id: int
    name: str
    email: Optional[str]
    role: str
    service_category: Optional[str]
    department: Optional[str]
    availability_status: str
    is_active: bool
    active_cases: int
    queued_cases: int
    current_issue_codes: list[str] = []

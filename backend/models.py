import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def _now():
    return datetime.now(timezone.utc)


def short_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


class Role(str, enum.Enum):
    CITIZEN = "citizen"
    ADMIN = "admin"
    INTERNAL_STAFF = "internal_staff"


class IssueCategory(str, enum.Enum):
    POTHOLE = "pothole"
    GARBAGE = "garbage"
    STREETLIGHT = "streetlight"
    DRAINAGE = "drainage"
    ROAD_INFRASTRUCTURE = "road_infrastructure"
    WATER_SUPPLY = "water_supply"
    OTHER = "other"


class ComplaintStatus(str, enum.Enum):
    SUBMITTED = "submitted"
    TRIAGED = "triaged"
    MERGED = "merged"
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REJECTED = "rejected"
    AWAITING_VERIFICATION = "awaiting_verification"
    DISPUTED = "disputed"
    REOPENED = "reopened"


class IssueStatus(str, enum.Enum):
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    REJECTED = "rejected"
    AWAITING_VERIFICATION = "awaiting_verification"
    DISPUTED = "disputed"
    REOPENED = "reopened"


class CompletionEvidenceStatus(str, enum.Enum):
    PENDING_WORKER_EVIDENCE = "pending_worker_evidence"
    VERIFIED = "verified"
    ADMIN_CONFIRMED = "admin_confirmed"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"


class PriorityBand(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=True)
    password_hash = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    otp_hash = Column(String, nullable=True)
    otp_expires_at = Column(DateTime, nullable=True)
    otp_attempts = Column(Integer, default=0, nullable=False)
    otp_requested_at = Column(DateTime, nullable=True)
    otp_provider = Column(String, nullable=True)
    role = Column(String, default=Role.CITIZEN.value, nullable=False)
    department = Column(String, nullable=True)
    service_category = Column(String, nullable=True)
    availability_status = Column(String, default="available", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    last_auto_assigned_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now)
    complaints = relationship("Complaint", back_populates="citizen")
    field_work_evidence = relationship("FieldWorkEvidence", back_populates="officer")
    completion_evidence = relationship("CitizenCompletionEvidence", back_populates="citizen")
    community_supports = relationship("CommunitySupport", back_populates="citizen")
    notifications = relationship(
        "Notification",
        back_populates="recipient",
        cascade="all, delete-orphan",
    )


class Location(Base):
    __tablename__ = "locations"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    aliases = Column(JSON, default=list)
    area_type = Column(String, nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    importance_weight = Column(Integer, default=10)
    is_gazetteer = Column(Boolean, default=True)
    complaints = relationship("Complaint", back_populates="location")
    civic_issues = relationship("CivicIssue", back_populates="location")


class CivicIssue(Base):
    __tablename__ = "civic_issues"
    id = Column(Integer, primary_key=True)
    issue_code = Column(String, unique=True, default=lambda: short_id("CI"))
    category = Column(String, nullable=False)
    representative_text = Column(Text, nullable=False)
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=True)
    location_text_raw = Column(String, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    priority_score = Column(Integer, default=0)
    priority_band = Column(String, default=PriorityBand.LOW.value)
    priority_breakdown = Column(JSON, default=list)
    status = Column(String, default=IssueStatus.OPEN.value)
    assigned_to = Column(String, nullable=True)
    department = Column(String, nullable=True)
    assigned_at = Column(DateTime, nullable=True)
    assignment_source = Column(String, nullable=True)
    assignment_note = Column(Text, nullable=True)
    complaint_count = Column(Integer, default=1)
    is_simulated = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    resolved_at = Column(DateTime, nullable=True)
    escalation_level = Column(Integer, default=0, nullable=False)
    escalated_at = Column(DateTime, nullable=True)
    escalation_reason = Column(Text, nullable=True)
    responsibility_result = Column(JSON, nullable=True)
    location = relationship("Location", back_populates="civic_issues")
    complaints = relationship("Complaint", back_populates="civic_issue")
    status_history = relationship(
        "StatusHistory",
        back_populates="civic_issue",
        cascade="all, delete-orphan",
    )
    activity_records = relationship(
        "ActivityRecord",
        cascade="all, delete-orphan",
    )
    official_responses = relationship(
        "OfficialResponse",
        cascade="all, delete-orphan",
        order_by="OfficialResponse.created_at",
    )
    responsibility_audit = relationship(
        "ResponsibilityDecisionAudit",
        cascade="all, delete-orphan",
        order_by="ResponsibilityDecisionAudit.created_at",
    )
    sla_record = relationship(
        "SLARecord",
        back_populates="civic_issue",
        uselist=False,
        cascade="all, delete-orphan",
    )
    duplicate_links = relationship(
        "DuplicateLink",
        back_populates="civic_issue",
        cascade="all, delete-orphan",
    )
    work_reviews = relationship("WorkReview", back_populates="civic_issue")
    community_supports = relationship(
        "CommunitySupport",
        back_populates="civic_issue",
        cascade="all, delete-orphan",
    )
    field_work_evidence = relationship(
        "FieldWorkEvidence",
        back_populates="civic_issue",
        cascade="all, delete-orphan",
    )
    completion_evidence = relationship(
        "CitizenCompletionEvidence",
        back_populates="civic_issue",
        cascade="all, delete-orphan",
    )

    @property
    def community_support_count(self):
        return len(self.community_supports)


class Complaint(Base):
    __tablename__ = "complaints"
    id = Column(Integer, primary_key=True)
    complaint_code = Column(String, unique=True, default=lambda: short_id("CF"))
    citizen_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    title = Column(String, nullable=True)
    raw_text = Column(Text, nullable=False)
    category = Column(String, nullable=True)
    category_confidence = Column(Float, nullable=True)
    category_terms = Column(JSON, default=list)
    location_id = Column(Integer, ForeignKey("locations.id"), nullable=True)
    location_text_raw = Column(String, nullable=True)
    location_confidence = Column(Float, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    severity_hint = Column(Integer, default=2)
    ai_predicted_category = Column(String, nullable=True)
    ai_category_confidence = Column(Float, nullable=True)
    ai_category_terms = Column(JSON, default=list)
    ai_review_status = Column(String, nullable=True)
    ai_review_note = Column(Text, nullable=True)
    ai_reviewed_by = Column(String, nullable=True)
    ai_reviewed_at = Column(DateTime, nullable=True)
    category_correction = Column(String, nullable=True)
    is_simulated = Column(Boolean, default=False, nullable=False)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=True)
    status = Column(String, default=ComplaintStatus.SUBMITTED.value)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    citizen = relationship("User", back_populates="complaints")
    location = relationship("Location", back_populates="complaints")
    civic_issue = relationship("CivicIssue", back_populates="complaints")
    attachments = relationship(
        "Attachment",
        back_populates="complaint",
        cascade="all, delete-orphan",
    )
    work_review = relationship(
        "WorkReview",
        back_populates="complaint",
        uselist=False,
        cascade="all, delete-orphan",
    )
    completion_evidence = relationship(
        "CitizenCompletionEvidence",
        back_populates="complaint",
        cascade="all, delete-orphan",
    )

    @property
    def citizen_name(self):
        return self.citizen.name if self.citizen is not None else None

    @property
    def citizen_email(self):
        return self.citizen.email if self.citizen is not None else None

    @property
    def citizen_phone(self):
        return self.citizen.phone if self.citizen is not None else None

    @property
    def review(self):
        return self.work_review

    @property
    def civic_issue_status(self):
        return self.civic_issue.status if self.civic_issue is not None else self.status

    @property
    def responsible_authority(self):
        issue = self.civic_issue
        if issue is None or not isinstance(issue.responsibility_result, dict):
            return None
        res = issue.responsibility_result
        return (
            res.get("responsible_organization")
            or res.get("authority")
            or res.get("suggested_authority")
        )

    @property
    def responsible_department(self):
        issue = self.civic_issue
        if issue is None:
            return None
        if isinstance(issue.responsibility_result, dict):
            dept = (
                issue.responsibility_result.get("department")
                or issue.responsibility_result.get("suggested_department")
            )
            if dept:
                return dept
        return issue.department

    @property
    def responsibility_verification_status(self):
        issue = self.civic_issue
        if issue is None or not isinstance(issue.responsibility_result, dict):
            return None
        return issue.responsibility_result.get("verification_status")

    @property
    def responsibility_simulated(self):
        issue = self.civic_issue
        if issue is None or not isinstance(issue.responsibility_result, dict):
            return bool(self.is_simulated)
        return bool(issue.responsibility_result.get("simulated") or self.is_simulated)

    @property
    def latest_update(self):
        issue = self.civic_issue
        if issue is None:
            return None
        if issue.official_responses:
            return issue.official_responses[-1].message
        if issue.status_history:
            ordered = sorted(issue.status_history, key=lambda h: h.changed_at)
            latest = ordered[-1]
            return f"Status: {latest.to_status.replace('_', ' ')}"
        return None

    @property
    def latest_update_at(self):
        issue = self.civic_issue
        if issue is None:
            return None
        if issue.official_responses:
            return issue.official_responses[-1].created_at
        if issue.status_history:
            ordered = sorted(issue.status_history, key=lambda h: h.changed_at)
            return ordered[-1].changed_at
        return None


class Attachment(Base):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    file_path = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    capture_mode = Column(String, nullable=True)
    uploaded_at = Column(DateTime, default=_now)
    ai_tags = Column(JSON, default=list)
    ai_confidence = Column(Float, nullable=True)
    ai_notes = Column(String, nullable=True)
    is_verified = Column(Boolean, default=False)
    complaint = relationship("Complaint", back_populates="attachments")


class WorkReview(Base):
    __tablename__ = "work_reviews"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), unique=True, nullable=False)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    citizen_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    officer_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    rating = Column(Integer, nullable=False)
    review = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)

    complaint = relationship("Complaint", back_populates="work_review")
    civic_issue = relationship("CivicIssue", back_populates="work_reviews")
    citizen = relationship("User", foreign_keys=[citizen_id])
    officer = relationship("User", foreign_keys=[officer_id])


class DuplicateLink(Base):
    __tablename__ = "duplicate_links"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    matched_against_complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=True)
    similarity = Column(Float, nullable=False)
    reason = Column(String, nullable=True)
    created_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="duplicate_links")


class CommunitySupport(Base):
    __tablename__ = "community_support"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    citizen_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="community_supports")
    citizen = relationship("User", back_populates="community_supports")


class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    recipient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=True)
    kind = Column(String, nullable=False)
    title = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now)
    recipient = relationship("User", back_populates="notifications")


class StatusHistory(Base):
    __tablename__ = "status_history"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    from_status = Column(String, nullable=True)
    to_status = Column(String, nullable=False)
    changed_by = Column(String, nullable=True)
    note = Column(String, nullable=True)
    changed_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="status_history")


class ActivityRecord(Base):
    __tablename__ = "activity_records"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    action = Column(String, nullable=False)
    previous_value = Column(String, nullable=True)
    new_value = Column(String, nullable=True)
    actor = Column(String, nullable=False)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)


class OfficialResponse(Base):
    __tablename__ = "official_responses"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    author = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="official_responses")


class ResponsibilityDecisionAudit(Base):
    __tablename__ = "responsibility_decision_audits"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    actor = Column(String, nullable=False)
    decision = Column(String, nullable=False)
    previous_authority = Column(String, nullable=True)
    authority = Column(String, nullable=False)
    previous_department = Column(String, nullable=True)
    department = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    previous_result = Column(JSON, nullable=True)
    new_result = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="responsibility_audit")


class SLARecord(Base):
    __tablename__ = "sla_records"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), unique=True, nullable=False)
    target_hours = Column(Integer, nullable=False)
    due_at = Column(DateTime, nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    state = Column(String, default="within_sla")
    deadline_updated_at = Column(DateTime, nullable=True)
    deadline_update_reason = Column(Text, nullable=True)
    escalation_level = Column(Integer, default=0, nullable=False)
    escalated_at = Column(DateTime, nullable=True)
    escalation_reason = Column(Text, nullable=True)
    civic_issue = relationship("CivicIssue", back_populates="sla_record")


class FieldWorkEvidence(Base):
    __tablename__ = "field_work_evidence"
    id = Column(Integer, primary_key=True)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    officer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    file_path = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    capture_mode = Column(String, nullable=False, default="live_camera")
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    note = Column(String, nullable=True)
    evidence_phase = Column(String, nullable=False, default="after")
    uploaded_at = Column(DateTime, default=_now)
    civic_issue = relationship("CivicIssue", back_populates="field_work_evidence")
    officer = relationship("User", back_populates="field_work_evidence")
    completion_evidence = relationship("CitizenCompletionEvidence", back_populates="matched_field_evidence")


class CitizenCompletionEvidence(Base):
    __tablename__ = "citizen_completion_evidence"
    id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.id"), nullable=False)
    civic_issue_id = Column(Integer, ForeignKey("civic_issues.id"), nullable=False)
    citizen_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    file_path = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    uploaded_at = Column(DateTime, default=_now)
    capture_mode = Column(String, nullable=False, default="live_camera")
    matched_field_evidence_id = Column(Integer, ForeignKey("field_work_evidence.id"), nullable=True)
    visual_similarity = Column(Float, nullable=True)
    location_distance_meters = Column(Float, nullable=True)
    location_score = Column(Float, nullable=True)
    verification_score = Column(Float, nullable=True)
    verification_status = Column(
        String,
        default=CompletionEvidenceStatus.PENDING_WORKER_EVIDENCE.value,
        nullable=False,
    )
    verification_note = Column(Text, nullable=True)
    reviewed_by = Column(String, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    complaint = relationship("Complaint", back_populates="completion_evidence")
    civic_issue = relationship("CivicIssue", back_populates="completion_evidence")
    citizen = relationship("User", back_populates="completion_evidence")
    matched_field_evidence = relationship(
        "FieldWorkEvidence",
        back_populates="completion_evidence",
        foreign_keys=[matched_field_evidence_id],
    )

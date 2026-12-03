from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from . import models
from .config import SLA_HOURS

AT_RISK_FRACTION = 0.75


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def upsert_sla(db: Session, issue: models.CivicIssue) -> models.SLARecord:
    target_hours = SLA_HOURS.get(issue.priority_band, SLA_HOURS["MEDIUM"])
    due_at = _aware(issue.created_at) + timedelta(hours=target_hours)
    record = issue.sla_record
    if record is None:
        record = db.query(models.SLARecord).filter(models.SLARecord.civic_issue_id == issue.id).first()
    if record is None:
        record = models.SLARecord(civic_issue_id=issue.id, target_hours=target_hours, due_at=due_at, state="within_sla")
        db.add(record)
    else:
        record.target_hours = target_hours
        record.due_at = due_at
        recompute_state(record)
    return record


def recompute_state(record: models.SLARecord) -> str:
    now = datetime.now(timezone.utc)
    due = _aware(record.due_at)
    if record.resolved_at is not None:
        resolved = _aware(record.resolved_at)
        record.state = "met" if resolved <= due else "breached"
        return record.state
    if now > due:
        record.state = "breached"
    else:
        opened_at = due - timedelta(hours=record.target_hours)
        window_seconds = (due - opened_at).total_seconds()
        elapsed_seconds = (now - opened_at).total_seconds()
        fraction = elapsed_seconds / window_seconds if window_seconds > 0 else 1
        record.state = "at_risk" if fraction >= AT_RISK_FRACTION else "within_sla"
    return record.state


def mark_resolved(record: models.SLARecord):
    record.resolved_at = datetime.now(timezone.utc)
    recompute_state(record)


def update_deadline(
    db: Session,
    issue: models.CivicIssue,
    due_at: datetime,
    reason: str,
    actor: str,
) -> models.SLARecord:
    record = issue.sla_record
    if record is None:
        record = upsert_sla(db, issue)
    previous = _aware(record.due_at)
    new_due = _aware(due_at)
    record.due_at = new_due
    record.deadline_updated_at = datetime.now(timezone.utc)
    record.deadline_update_reason = reason.strip()
    if issue.status not in {
        models.IssueStatus.RESOLVED.value,
        models.IssueStatus.REJECTED.value,
    }:
        recompute_state(record)
    db.add(models.ActivityRecord(
        civic_issue_id=issue.id,
        action="Deadline updated",
        previous_value=previous.isoformat(),
        new_value=new_due.isoformat(),
        actor=actor,
        reason=reason.strip(),
    ))
    db.flush()
    return record


def escalate_overdue(db: Session) -> int:
    now = datetime.now(timezone.utc)
    escalated = 0
    records = db.query(models.SLARecord).join(models.CivicIssue).filter(
        models.CivicIssue.status.notin_({
            models.IssueStatus.RESOLVED.value,
            models.IssueStatus.REJECTED.value,
        })
    ).all()
    for record in records:
        recompute_state(record)
        due = _aware(record.due_at)
        issue = record.civic_issue
        if now <= due or issue.status in {
            models.IssueStatus.RESOLVED.value,
            models.IssueStatus.REJECTED.value,
        }:
            continue
        overdue_by = now - due
        level = 1 if overdue_by.total_seconds() <= 24 * 3600 else 2
        if record.escalation_level < level:
            previous_level = record.escalation_level
            reason = (
                f"Deadline passed by {round(overdue_by.total_seconds() / 3600, 1)} hours "
                f"and the case is not resolved."
            )
            record.escalation_level = level
            record.escalated_at = now
            record.escalation_reason = reason
            issue.escalation_level = level
            issue.escalated_at = now
            issue.escalation_reason = reason
            db.add(models.ActivityRecord(
                civic_issue_id=issue.id,
                action="Escalation",
                previous_value=str(previous_level) if previous_level else None,
                new_value=f"Level {level}",
                actor="CivicFix Escalation Engine",
                reason=reason,
            ))
            from .notifications import notify_issue_citizens
            notify_issue_citizens(
                db,
                issue,
                kind="overdue_escalated",
                title=f"Level {level} escalation",
                message=reason,
            )
            escalated += 1
    db.commit()
    return escalated

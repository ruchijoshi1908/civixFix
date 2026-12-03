from sqlalchemy.orm import Session

from . import models


def add_notification(
    db: Session,
    *,
    recipient_id: int,
    kind: str,
    title: str,
    message: str,
    civic_issue_id: int | None = None,
) -> models.Notification:
    notification = models.Notification(
        recipient_id=recipient_id,
        civic_issue_id=civic_issue_id,
        kind=kind,
        title=title,
        message=message,
    )
    db.add(notification)
    return notification


def notify_issue_citizens(
    db: Session,
    issue: models.CivicIssue,
    *,
    kind: str,
    title: str,
    message: str,
) -> int:
    recipient_ids = {
        complaint.citizen_id
        for complaint in issue.complaints
        if complaint.citizen_id is not None
    }
    for recipient_id in recipient_ids:
        add_notification(
            db,
            recipient_id=recipient_id,
            civic_issue_id=issue.id,
            kind=kind,
            title=title,
            message=message,
        )
    return len(recipient_ids)

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from . import models
from .config import UPLOAD_DIR
from .database import (
    Base,
    GuestDemoSessionLocal,
    guest_demo_database_isolated,
    guest_demo_engine,
)
from .security import create_access_token
from .seed import seed_if_empty
from .worker_provisioning import ADMIN_ACCOUNTS, INTERNAL_STAFF_RECORDS, provision_accounts

DEMO_CITIZEN_EMAIL = "demo.citizen@civicfix.demo"
DEMO_ROLES = {
    models.Role.CITIZEN.value: DEMO_CITIZEN_EMAIL,
    models.Role.ADMIN.value: ADMIN_ACCOUNTS[0].email,
}


def _ensure_demo_personas(db: Session) -> None:
    provision_accounts(db)
    citizen = (
        db.query(models.User)
        .filter(models.User.email == DEMO_CITIZEN_EMAIL)
        .first()
    )
    created_citizen = citizen is None
    if citizen is None:
        citizen = models.User(
            name="Demo Citizen",
            email=DEMO_CITIZEN_EMAIL,
            role=models.Role.CITIZEN.value,
            is_active=True,
        )
        db.add(citizen)
        db.flush()

    if created_citizen:
        sample = (
            db.query(models.Complaint)
            .filter(
                models.Complaint.raw_text
                == "Large pothole near Indiranagar 100 Feet Road junction, several two-wheelers nearly skidded."
            )
            .first()
        )
        resolved_sample = (
            db.query(models.Complaint)
            .filter(
                models.Complaint.raw_text
                == "Footpath tiles near Banashankari 2nd Stage park are broken and uneven, tripping hazard for elderly pedestrians."
            )
            .first()
        )
        officer = (
            db.query(models.User)
            .filter(models.User.email == INTERNAL_STAFF_RECORDS[0].email)
            .first()
        )
        if sample:
            sample.citizen_id = citizen.id
        if resolved_sample:
            resolved_sample.citizen_id = citizen.id
        if sample and sample.civic_issue and officer:
            issue = sample.civic_issue
            if issue.status in {
                models.IssueStatus.OPEN.value,
                models.IssueStatus.ASSIGNED.value,
            }:
                previous_status = issue.status
                issue.status = models.IssueStatus.ASSIGNED.value
                issue.assigned_to = officer.name
                issue.assigned_at = issue.created_at
                issue.assignment_source = "Demo sample assignment"
                issue.assignment_note = "Fictional Bengaluru demo case assigned to internal staff."
                for complaint in issue.complaints:
                    complaint.status = models.ComplaintStatus.ASSIGNED.value
                if previous_status != models.IssueStatus.ASSIGNED.value:
                    db.add(
                        models.StatusHistory(
                            civic_issue_id=issue.id,
                            from_status=previous_status,
                            to_status=models.IssueStatus.ASSIGNED.value,
                            changed_by="Government/Admin",
                            note="Fictional Bengaluru demo case assigned by Government/Admin.",
                        )
                    )


def initialize_guest_demo() -> None:
    if not guest_demo_database_isolated():
        return
    Base.metadata.create_all(bind=guest_demo_engine)
    db = GuestDemoSessionLocal()
    db.info["scope"] = "guest_demo"
    try:
        # Refresh legacy non-Bengaluru demo seed data if present in the guest DB.
        legacy_location = (
            db.query(models.Location)
            .filter(models.Location.name == "Gate 2, City Engineering College")
            .first()
        )
        if legacy_location is not None:
            reset_guest_demo(db)
        else:
            seed_if_empty(db)
            _ensure_demo_personas(db)
            db.commit()
    finally:
        db.close()


def create_demo_session(db: Session, role: str):
    email = DEMO_ROLES.get(role)
    if not email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Choose citizen or admin for the demo role.",
        )
    user = (
        db.query(models.User)
        .filter(models.User.email == email, models.User.is_active.is_(True))
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The guest demo personas are not initialized.",
        )
    return {
        "access_token": create_access_token(user, guest_demo=True),
        "token_type": "bearer",
        "user": user,
        "demo_mode": True,
    }


def reset_guest_demo(db: Session) -> None:
    if not guest_demo_database_isolated() or db.info.get("scope") != "guest_demo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reset is only available in the isolated guest demo.",
        )
    if db.get_bind().url != guest_demo_engine.url:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reset refused because this session is not using the guest database.",
        )
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()
    db.expunge_all()
    seed_if_empty(db)
    _ensure_demo_personas(db)
    db.commit()

    upload_dir = UPLOAD_DIR.resolve()
    if upload_dir.is_dir():
        for path in upload_dir.iterdir():
            if path.is_file() and path.name.startswith("guest-demo-"):
                path.unlink()


def upload_prefix_for(db: Session) -> str:
    return "guest-demo-" if db.info.get("scope") == "guest_demo" else ""

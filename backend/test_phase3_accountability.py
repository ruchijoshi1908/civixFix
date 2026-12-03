import unittest
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, schemas, sla_utils
from backend.database import Base
from backend.routers import civic_issues, complaints, field_officer


class Phase3AccountabilityTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def make_issue(self, status=models.IssueStatus.ASSIGNED.value):
        issue = models.CivicIssue(
            category="pothole",
            representative_text="Pothole at test location",
            status=status,
            priority_band="HIGH",
            priority_score=65,
            complaint_count=1,
        )
        self.session.add(issue)
        self.session.flush()
        sla = models.SLARecord(
            civic_issue_id=issue.id,
            target_hours=48,
            due_at=datetime.now(timezone.utc) + timedelta(hours=48),
        )
        self.session.add(sla)
        issue.sla_record = sla
        self.session.flush()
        return issue

    def test_sla_deadline_creation_and_admin_update(self):
        issue = self.make_issue()
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        self.session.add(admin)
        self.session.flush()

        old_due = issue.sla_record.due_at
        new_due = datetime.now(timezone.utc) + timedelta(hours=72)
        record = sla_utils.update_deadline(
            self.session,
            issue,
            new_due,
            "New municipal inspection window",
            admin.name,
        )
        self.session.commit()

        record_due = record.due_at
        if record_due.tzinfo is None:
            record_due = record_due.replace(tzinfo=timezone.utc)
        old_due_aware = old_due
        if old_due_aware.tzinfo is None:
            old_due_aware = old_due_aware.replace(tzinfo=timezone.utc)
        self.assertGreater(record_due, old_due_aware)
        self.assertEqual(record.deadline_update_reason, "New municipal inspection window")
        audit = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Deadline updated",
        ).first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.actor, "Admin")

    def test_overdue_detection_and_duplicate_escalation_prevention(self):
        issue = self.make_issue(status=models.IssueStatus.IN_PROGRESS.value)
        issue.sla_record.due_at = datetime.now(timezone.utc) - timedelta(hours=2)
        issue.sla_record.target_hours = 48
        self.session.flush()

        first = sla_utils.escalate_overdue(self.session)
        second = sla_utils.escalate_overdue(self.session)

        self.assertGreaterEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertGreaterEqual(issue.sla_record.escalation_level, 1)
        count = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Escalation",
        ).count()
        self.assertEqual(count, 1)

    def test_officer_cannot_access_an_issue_assigned_to_another_worker(self):
        issue = self.make_issue()
        worker = models.User(
            name="Assigned Worker",
            role=models.Role.FIELD_OFFICER.value,
            service_category="pothole",
        )
        other = models.User(
            name="Other Worker",
            role=models.Role.FIELD_OFFICER.value,
            service_category="pothole",
        )
        issue.assigned_to = worker.name
        self.session.add_all([worker, other])
        self.session.flush()

        with self.assertRaises(HTTPException) as context:
            field_officer.update_status(
                issue.id,
                schemas.StatusUpdate(status="in_progress"),
                db=self.session,
                current_user=other,
            )
        self.assertEqual(context.exception.status_code, 403)

    def test_evidence_rejects_unsupported_file_type(self):
        photo = UploadFile(
            file=__import__("io").BytesIO(b"not-an-image"),
            filename="document.pdf",
            headers={"content-type": "application/pdf"},
        )
        with self.assertRaises(HTTPException) as context:
            field_officer._validate_photo(photo)
        self.assertEqual(context.exception.status_code, 400)

    def test_citizen_cannot_verify_another_users_complaint(self):
        owner = models.User(name="Owner", role=models.Role.CITIZEN.value)
        stranger = models.User(name="Stranger", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.AWAITING_VERIFICATION.value)
        complaint = models.Complaint(
            citizen=owner,
            raw_text="Pothole at owner location",
            category="pothole",
            civic_issue=issue,
        )
        self.session.add_all([owner, stranger, complaint])
        self.session.flush()

        with self.assertRaises(HTTPException) as context:
            complaints.verify_resolution(
                complaint.complaint_code,
                db=self.session,
                current_user=stranger,
            )
        self.assertEqual(context.exception.status_code, 403)

    def test_citizen_dispute_changes_status_and_creates_audit(self):
        owner = models.User(name="Owner", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.AWAITING_VERIFICATION.value)
        complaint = models.Complaint(
            citizen=owner,
            raw_text="Pothole at owner location",
            category="pothole",
            civic_issue=issue,
        )
        self.session.add_all([owner, complaint])
        self.session.flush()

        reviewed = complaints.dispute_resolution(
            complaint.complaint_code,
            schemas.CitizenResolutionDecision(reason="The pothole is still open."),
            db=self.session,
            current_user=owner,
        )
        audit = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Citizen dispute",
        ).first()

        self.assertEqual(issue.status, models.IssueStatus.DISPUTED.value)
        self.assertEqual(reviewed.status, models.IssueStatus.DISPUTED.value)
        self.assertIsNotNone(audit)
        self.assertIn("still open", audit.reason)

    def test_admin_can_reopen_disputed_complaint(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        worker = models.User(
            name="Worker",
            role=models.Role.FIELD_OFFICER.value,
            service_category="pothole",
            is_active=True,
        )
        issue = self.make_issue(status=models.IssueStatus.DISPUTED.value)
        issue.assigned_to = "Old Worker"
        self.session.add_all([admin, worker])
        self.session.flush()

        reopened = civic_issues.reopen_issue(
            issue.id,
            schemas.ReopenIssueRequest(
                reason="Citizen dispute requires reassessment.",
                assigned_to=worker.name,
            ),
            db=self.session,
            current_user=admin,
        )

        self.assertEqual(issue.status, models.IssueStatus.ASSIGNED.value)
        self.assertEqual(issue.assigned_to, worker.name)
        audit = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Complaint reopened",
        ).first()
        self.assertIsNotNone(audit)
        reassignment = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Reassignment",
        ).first()
        self.assertIsNotNone(reassignment)


if __name__ == "__main__":
    unittest.main()

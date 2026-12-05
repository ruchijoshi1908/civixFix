import unittest
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import tempfile
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, schemas, sla_utils
from backend.database import Base
from backend.routers import civic_issues, complaints
from backend.security import create_access_token, get_current_user
from fastapi.security import HTTPAuthorizationCredentials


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

    def test_internal_staff_cannot_authenticate_or_update_issues(self):
        worker = models.User(
            name="Internal Staff",
            role=models.Role.INTERNAL_STAFF.value,
        )
        self.session.add(worker)
        self.session.flush()
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=create_access_token(worker),
        )
        with self.assertRaises(HTTPException) as context:
            get_current_user(credentials, self.session)
        self.assertEqual(context.exception.status_code, 401)

    def test_admin_work_evidence_rejects_unsupported_file_type(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        self.session.add(admin)
        issue = self.make_issue()
        self.session.flush()
        photo = UploadFile(
            file=__import__("io").BytesIO(b"not-an-image"),
            filename="document.pdf",
            headers={"content-type": "application/pdf"},
        )
        with self.assertRaises(HTTPException) as context:
            civic_issues.upload_admin_work_evidence(
                issue.id,
                latitude=12.9,
                longitude=77.6,
                capture_mode="live_camera",
                evidence_phase="after",
                note=None,
                photo=photo,
                db=self.session,
                current_user=admin,
            )
        self.assertEqual(context.exception.status_code, 400)

    def test_admin_can_attach_live_geotagged_work_evidence(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.IN_PROGRESS.value)
        complaint = models.Complaint(
            citizen=citizen,
            civic_issue=issue,
            raw_text="Pothole repair",
            category="pothole",
        )
        self.session.add_all([admin, citizen, complaint])
        self.session.flush()
        image_bytes = BytesIO()
        Image.new("RGB", (4, 4), color="green").save(image_bytes, format="PNG")
        image_bytes.seek(0)
        photo = UploadFile(
            file=image_bytes,
            filename="work.png",
            headers={"content-type": "image/png"},
        )
        with tempfile.TemporaryDirectory() as upload_dir, patch(
            "backend.routers.civic_issues.UPLOAD_DIR",
            Path(upload_dir),
        ):
            result = civic_issues.upload_admin_work_evidence(
                issue.id,
                latitude=12.9716,
                longitude=77.5946,
                capture_mode="live_camera",
                evidence_phase="after",
                note="Repair completed",
                photo=photo,
                db=self.session,
                current_user=admin,
            )
            self.assertTrue(Path(result.file_path).is_file())

        self.assertEqual(result.officer_id, admin.id)
        self.assertEqual(issue.status, models.IssueStatus.AWAITING_VERIFICATION.value)
        self.assertEqual(
            self.session.query(models.CitizenCompletionEvidence).count(),
            0,
        )

    def test_resolution_requires_public_explanation_and_keeps_admin_notes_private(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.IN_PROGRESS.value)
        issue.assigned_to = "Internal staff member"
        complaint = models.Complaint(
            citizen=citizen,
            civic_issue=issue,
            raw_text="Pothole has been repaired",
            category="pothole",
        )
        self.session.add_all([admin, citizen, complaint])
        self.session.flush()

        with self.assertRaises(HTTPException) as missing_message:
            civic_issues.update_status(
                issue.id,
                schemas.StatusUpdate(status="resolved", note="Private inspection note"),
                db=self.session,
                current_user=admin,
            )
        self.assertEqual(missing_message.exception.status_code, 422)
        self.assertEqual(issue.status, models.IssueStatus.IN_PROGRESS.value)

        civic_issues.update_status(
            issue.id,
            schemas.StatusUpdate(
                status="resolved",
                note="Private inspection note",
                public_message="The pothole was filled and inspected by the maintenance team.",
            ),
            db=self.session,
            current_user=admin,
        )
        citizen_view = civic_issues.get_civic_issue(issue.id, self.session, citizen)
        self.assertEqual(citizen_view.official_responses[0].message, "The pothole was filled and inspected by the maintenance team.")
        self.assertEqual(citizen_view.official_responses[0].author, "Government/Admin")
        self.assertIsNone(citizen_view.assigned_to)
        self.assertEqual(citizen_view.activity_records, [])
        self.assertTrue(all(history.note is None for history in citizen_view.status_history))
        admin_audit = self.session.query(models.ActivityRecord).filter_by(
            civic_issue_id=issue.id,
            action="Admin status update",
        ).one()
        self.assertEqual(admin_audit.reason, "Private inspection note")

    def test_completion_confirmation_requires_a_public_explanation(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.AWAITING_VERIFICATION.value)
        complaint = models.Complaint(
            citizen=citizen,
            civic_issue=issue,
            raw_text="Pothole repair",
            category="pothole",
        )
        self.session.add_all([admin, citizen, complaint])
        self.session.flush()
        evidence = models.CitizenCompletionEvidence(
            complaint_id=complaint.id,
            civic_issue_id=issue.id,
            citizen_id=citizen.id,
            file_path="citizen-evidence.jpg",
            latitude=12.9716,
            longitude=77.5946,
            verification_status=models.CompletionEvidenceStatus.VERIFIED.value,
        )
        self.session.add(evidence)
        self.session.flush()

        with self.assertRaises(HTTPException) as missing_message:
            civic_issues.decide_completion_evidence(
                issue.id,
                evidence.id,
                schemas.CompletionEvidenceDecision(approved=True, note="Internal note only"),
                db=self.session,
                current_user=admin,
            )
        self.assertEqual(missing_message.exception.status_code, 422)

        civic_issues.decide_completion_evidence(
            issue.id,
            evidence.id,
            schemas.CompletionEvidenceDecision(
                approved=True,
                note="Internal note only",
                public_message="The repair is complete and the submitted evidence has been reviewed.",
            ),
            db=self.session,
            current_user=admin,
        )
        citizen_view = civic_issues.get_civic_issue(issue.id, self.session, citizen)
        self.assertEqual(issue.status, models.IssueStatus.RESOLVED.value)
        self.assertEqual(citizen_view.official_responses[0].message, "The repair is complete and the submitted evidence has been reviewed.")
        self.assertEqual(citizen_view.activity_records, [])

    def test_citizen_cannot_verify_resolution_before_official_explanation(self):
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        issue = self.make_issue(status=models.IssueStatus.AWAITING_VERIFICATION.value)
        complaint = models.Complaint(
            citizen=citizen,
            civic_issue=issue,
            raw_text="Pothole repair",
            category="pothole",
        )
        self.session.add_all([citizen, complaint])
        self.session.flush()

        with self.assertRaises(HTTPException) as missing_response:
            complaints.verify_resolution(
                complaint.complaint_code,
                db=self.session,
                current_user=citizen,
            )
        self.assertEqual(missing_response.exception.status_code, 400)
        self.session.add(models.OfficialResponse(
            civic_issue_id=issue.id,
            author="Admin",
            message="The repair was completed and checked.",
        ))
        self.session.flush()

        complaints.verify_resolution(
            complaint.complaint_code,
            db=self.session,
            current_user=citizen,
        )
        self.assertEqual(issue.status, models.IssueStatus.RESOLVED.value)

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
            role=models.Role.INTERNAL_STAFF.value,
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

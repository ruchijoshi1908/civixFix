import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, notifications
from backend.database import Base
from backend.routers import complaints, dashboard
from backend.main import app


class ReleaseReadinessTests(unittest.TestCase):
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

    def test_no_field_personnel_routes_are_registered(self):
        paths = {route.path for route in app.routes}
        self.assertFalse(any(path.startswith("/field-officer") for path in paths))
        self.assertIn("/civic-issues/{issue_id}/work-evidence", paths)
        self.assertIn("/civic-issues/{issue_id}/official-responses", paths)

    def test_notification_creation_read_and_ownership(self):
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        other = models.User(name="Other", role=models.Role.CITIZEN.value)
        issue = models.CivicIssue(
            category="pothole",
            representative_text="Pothole",
        )
        self.session.add_all([citizen, other, issue])
        self.session.flush()
        item = notifications.add_notification(
            self.session,
            recipient_id=citizen.id,
            civic_issue_id=issue.id,
            kind="status_change",
            title="Status changed",
            message="The complaint was assigned.",
        )
        self.session.commit()
        self.assertFalse(item.is_read)
        visible = (
            self.session.query(models.Notification)
            .filter_by(recipient_id=citizen.id)
            .count()
        )
        hidden = (
            self.session.query(models.Notification)
            .filter_by(recipient_id=other.id)
            .count()
        )
        self.assertEqual(visible, 1)
        self.assertEqual(hidden, 0)

    def test_hotspots_require_real_database_coordinates(self):
        issue_a = models.CivicIssue(
            category="pothole",
            representative_text="Pothole A",
            latitude=18.5205,
            longitude=73.8567,
            complaint_count=2,
        )
        issue_b = models.CivicIssue(
            category="pothole",
            representative_text="Pothole B",
            latitude=18.5206,
            longitude=73.8568,
            complaint_count=1,
        )
        issue_c = models.CivicIssue(
            category="garbage",
            representative_text="Garbage C",
            latitude=None,
            longitude=None,
            complaint_count=1,
        )
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        self.session.add_all([issue_a, issue_b, issue_c, admin])
        self.session.flush()

        result = dashboard.get_hotspots(db=self.session, current_user=admin)
        self.assertEqual(len(result["hotspots"]), 1)
        self.assertEqual(result["hotspots"][0]["complaint_count"], 3)

    def test_dashboard_department_distribution_is_database_backed(self):
        issue = models.CivicIssue(
            category="pothole",
            representative_text="Pothole",
            department="Pothole Response",
            priority_band="HIGH",
            status=models.IssueStatus.OPEN.value,
        )
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        self.session.add_all([issue, admin])
        self.session.flush()

        result = dashboard.get_metrics(db=self.session, current_user=admin)
        self.assertEqual(result.by_department["Pothole Response"], 1)

    def test_demo_reset_is_blocked_outside_demo_mode(self):
        from backend.reset_demo import reset_demo_database
        from unittest.mock import patch

        with patch("backend.reset_demo.DEMO_MODE", False):
            with self.assertRaisesRegex(RuntimeError, "disabled"):
                reset_demo_database(self.session)

    def test_citizen_report_accepts_manual_location_without_photo(self):
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        self.session.add(citizen)
        self.session.flush()

        def fake_triage(db, complaint, **_kwargs):
            issue = models.CivicIssue(
                category="other",
                representative_text=complaint.raw_text,
                location_text_raw=complaint.location_text_raw,
            )
            db.add(issue)
            db.flush()
            complaint.civic_issue = issue
            complaint.category = "other"
            db.flush()
            return {
                "issue": issue,
                "sla_record": SimpleNamespace(due_at=None, target_hours=24),
                "duplicate_info": {"is_duplicate": False},
                "location_matched": False,
            }

        with patch.object(complaints, "run_triage", side_effect=fake_triage), \
             patch.object(
                 complaints,
                 "_load_complaint_for_response",
                 side_effect=lambda db, complaint_id: db.query(models.Complaint)
                 .filter_by(id=complaint_id)
                 .one(),
             ):
            response = complaints.create_complaint(
                raw_text="The drain is overflowing",
                language=None,
                selected_category=None,
                citizen_name=None,
                citizen_phone=None,
                latitude=None,
                longitude=None,
                location_text="Cedar Park",
                photo_latitude=None,
                photo_longitude=None,
                photo_capture_mode="none",
                image=None,
                db=self.session,
                current_user=citizen,
            )

        self.assertEqual(response.complaint.location_text_raw, "Cedar Park")
        self.assertEqual(response.complaint.attachments, [])
        self.assertEqual(
            response.responsibility_result["status"],
            "insufficient_location_data",
        )
        self.assertEqual(
            self.session.query(models.CivicIssue).one().responsibility_result["status"],
            "insufficient_location_data",
        )
        self.assertEqual(
            self.session.query(models.Attachment).count(),
            0,
        )

    def test_photo_metadata_without_a_photo_is_rejected(self):
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        self.session.add(citizen)
        self.session.flush()

        with self.assertRaises(HTTPException) as invalid_photo:
            complaints.create_complaint(
                raw_text="The drain is overflowing",
                language=None,
                selected_category=None,
                citizen_name=None,
                citizen_phone=None,
                latitude=None,
                longitude=None,
                location_text="Cedar Park",
                photo_latitude=None,
                photo_longitude=None,
                photo_capture_mode="live_camera",
                image=None,
                db=self.session,
                current_user=citizen,
            )

        self.assertEqual(invalid_photo.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()

import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from backend import models, schemas
from backend import guest_demo
from backend.database import (
    Base,
    get_db,
    guest_demo_engine,
)
from backend.routers.auth import (
    login,
    register,
    request_citizen_otp,
    verify_citizen_otp,
)
from backend.routers import civic_issues, complaints
from backend.department_mapping import department_for_category
from backend.security import (
    create_access_token,
    decode_access_token,
    get_current_user,
    hash_otp,
    hash_password,
)
from backend.worker_provisioning import ADMIN_ACCOUNTS, INTERNAL_STAFF_RECORDS


class GuestDemoTests(unittest.TestCase):
    def setUp(self):
        self.production_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.demo_engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.production_engine)
        Base.metadata.create_all(self.demo_engine)
        self.ProductionSession = sessionmaker(bind=self.production_engine)
        self.DemoSession = sessionmaker(bind=self.demo_engine)
        self.production = self.ProductionSession()
        self.demo = self.DemoSession()
        self.upload_dir = tempfile.TemporaryDirectory()
        self.production.info["scope"] = "production"
        self.demo.info["scope"] = "guest_demo"

        self.live_admin = models.User(
            name="Live Admin",
            email="live-admin@example.test",
            role=models.Role.ADMIN.value,
            password_hash=hash_password("correct horse battery"),
        )
        self.demo_citizen = models.User(
            name="Demo Citizen",
            email=guest_demo.DEMO_CITIZEN_EMAIL,
            role=models.Role.CITIZEN.value,
        )
        self.demo_admin = models.User(
            name="Demo Admin",
            email=ADMIN_ACCOUNTS[0].email,
            role=models.Role.ADMIN.value,
        )
        self.demo_officer = models.User(
            name="Demo Officer",
            email=INTERNAL_STAFF_RECORDS[0].email,
            role=models.Role.INTERNAL_STAFF.value,
            service_category="pothole",
            department="Pothole Response",
        )
        self.live_officer = models.User(
            name="Live Officer",
            email="live-officer@example.test",
            role=models.Role.INTERNAL_STAFF.value,
            service_category="pothole",
            password_hash=hash_password("legacy staff password"),
        )
        self.live_citizen = models.User(
            name="Live Citizen",
            email="live-citizen@example.test",
            role=models.Role.CITIZEN.value,
            password_hash=hash_password("citizen password"),
        )
        self.production.add(self.live_admin)
        self.production.add(self.live_officer)
        self.production.add(self.live_citizen)
        self.demo.add_all([self.demo_citizen, self.demo_admin, self.demo_officer])
        self.production.commit()
        self.demo.commit()

    def tearDown(self):
        self.production.close()
        self.demo.close()
        self.production_engine.dispose()
        self.demo_engine.dispose()
        self.upload_dir.cleanup()

    def test_only_citizen_and_admin_accounts_can_log_in(self):
        response = login(
            schemas.LoginRequest(
                email="LIVE-ADMIN@example.test",
                password="correct horse battery",
            ),
            self.production,
        )
        self.assertEqual(response.user.role, models.Role.ADMIN.value)
        self.assertNotIn("correct horse battery", self.live_admin.password_hash)
        self.assertEqual(decode_access_token(response.access_token)["role"], "admin")
        with self.assertRaises(HTTPException) as internal_staff_login:
            login(
                schemas.LoginRequest(
                    email="live-officer@example.test",
                    password="legacy staff password",
                ),
                self.production,
            )
        self.assertEqual(internal_staff_login.exception.status_code, 401)
        citizen_response = login(
            schemas.LoginRequest(
                email="live-citizen@example.test",
                password="citizen password",
            ),
            self.production,
        )
        self.assertEqual(citizen_response.user.role, models.Role.CITIZEN.value)
        with self.assertRaises(HTTPException) as invalid_citizen_password:
            login(
                schemas.LoginRequest(
                    email="live-citizen@example.test",
                    password="incorrect password",
                ),
                self.production,
            )
        self.assertEqual(invalid_citizen_password.exception.status_code, 401)

        with self.assertRaises(HTTPException) as bad_password:
            login(
                schemas.LoginRequest(
                    email="live-admin@example.test",
                    password="incorrect password",
                ),
                self.production,
            )
        self.assertEqual(bad_password.exception.status_code, 401)

        self.live_admin.is_active = False
        self.production.commit()
        with self.assertRaises(HTTPException) as inactive:
            login(
                schemas.LoginRequest(
                    email="live-admin@example.test",
                    password="correct horse battery",
                ),
                self.production,
            )
        self.assertEqual(inactive.exception.status_code, 401)

    def test_demo_otp_is_rejected_outside_an_isolated_demo_process(self):
        with patch("backend.routers.auth.DEMO_MODE", False), \
             patch("backend.routers.auth.OTP_DEMO_MODE", True), \
             patch("backend.routers.auth.DATABASE_URL", "sqlite:///live.db"), \
             patch("backend.routers.auth.DEMO_DATABASE_URL", "sqlite:///demo.db"), \
             patch("backend.routers.auth.OTP_PROVIDER", "auto"), \
             patch("backend.routers.auth._twilio_ready", return_value=False):
            with self.assertRaises(HTTPException) as unavailable:
                request_citizen_otp(
                    schemas.CitizenOtpRequest(
                        phone="9876543210",
                        name="OTP Test Citizen",
                    ),
                    self.production,
                )
        self.assertEqual(unavailable.exception.status_code, 503)
        self.assertIsNone(
            self.production.query(models.User)
            .filter_by(phone="9876543210")
            .first()
        )

    def test_citizen_otp_verification_issues_a_citizen_session(self):
        from datetime import datetime, timedelta, timezone

        citizen = models.User(
            name="OTP Citizen",
            phone="9876543210",
            role=models.Role.CITIZEN.value,
            otp_hash=hash_otp("9876543210", "123456"),
            otp_expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            otp_requested_at=datetime.now(timezone.utc),
            otp_provider="demo",
        )
        self.production.add(citizen)
        self.production.commit()
        response = verify_citizen_otp(
            schemas.CitizenOtpVerifyRequest(phone="9876543210", otp="123456"),
            self.production,
        )
        self.assertEqual(response.user.role, models.Role.CITIZEN.value)
        self.assertEqual(
            decode_access_token(response.access_token)["sub"],
            str(citizen.id),
        )

    def test_registration_with_demo_token_stays_in_demo_scope(self):
        response = register(
            schemas.RegisterRequest(
                name="Guest Citizen",
                email="guest-registration@example.test",
                password="secure password",
            ),
            self.demo,
        )
        self.assertTrue(response.demo_mode)
        self.assertEqual(
            decode_access_token(response.access_token)["scope"],
            "guest_demo",
        )
        created = (
            self.demo.query(models.User)
            .filter_by(email="guest-registration@example.test")
            .one()
        )
        self.assertNotEqual(created.password_hash, "secure password")
        login_response = login(
            schemas.LoginRequest(
                email="guest-registration@example.test",
                password="secure password",
            ),
            self.demo,
        )
        self.assertTrue(login_response.demo_mode)
        self.assertEqual(
            decode_access_token(login_response.access_token)["scope"],
            "guest_demo",
        )
        self.assertIsNone(
            self.production.query(models.User)
            .filter_by(email="guest-registration@example.test")
            .first()
        )

    def test_demo_tokens_are_bound_to_demo_database_scope(self):
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=create_access_token(self.demo_citizen, guest_demo=True),
        )
        with self.assertRaises(HTTPException) as wrong_scope:
            get_current_user(credentials, self.production)
        self.assertEqual(wrong_scope.exception.status_code, 401)
        self.assertEqual(
            get_current_user(credentials, self.demo).id,
            self.demo_citizen.id,
        )

        demo_payload = decode_access_token(credentials.credentials)
        request = Request({
            "type": "http",
            "headers": [(b"authorization", f"Bearer {credentials.credentials}".encode())],
        })
        generator = get_db(request)
        selected = next(generator)
        try:
            self.assertEqual(selected.info["scope"], "guest_demo")
            self.assertEqual(selected.get_bind().url, guest_demo_engine.url)
        finally:
            generator.close()

        live_token = create_access_token(self.live_admin)
        live_request = Request({
            "type": "http",
            "headers": [(b"authorization", f"Bearer {live_token}".encode())],
        })
        live_generator = get_db(live_request)
        live_selected = next(live_generator)
        try:
            self.assertEqual(live_selected.info["scope"], "production")
        finally:
            live_generator.close()
        self.assertEqual(demo_payload["scope"], "guest_demo")

    def test_citizen_and_admin_demo_roles_share_fictional_database_identities(self):
        for role, expected_email in guest_demo.DEMO_ROLES.items():
            response = guest_demo.create_demo_session(self.demo, role)
            self.assertEqual(response["user"].email, expected_email)
            claims = decode_access_token(response["access_token"])
            self.assertEqual(claims["scope"], "guest_demo")
            self.assertEqual(claims["role"], role)
        self.assertEqual(set(guest_demo.DEMO_ROLES), {"citizen", "admin"})
        with self.assertRaises(HTTPException):
            guest_demo.create_demo_session(self.demo, "field_officer")

        live_issue = models.CivicIssue(
            category="pothole",
            representative_text="Live record",
        )
        demo_issue = models.CivicIssue(
            category="pothole",
            representative_text="Fictional demo record",
        )
        self.production.add(live_issue)
        self.demo.add(demo_issue)
        self.production.commit()
        self.demo.commit()

        citizen_db = self.DemoSession()
        authority_db = self.DemoSession()
        self.assertEqual(
            citizen_db.query(models.CivicIssue).one().representative_text,
            authority_db.query(models.CivicIssue).one().representative_text,
        )
        citizen_db.close()
        authority_db.close()

    def test_citizen_and_admin_manage_the_same_isolated_demo_complaint(self):
        def fake_triage(db, complaint, **_kwargs):
            issue = models.CivicIssue(
                category="pothole",
                representative_text=complaint.raw_text,
                location_text_raw=complaint.location_text_raw,
                latitude=complaint.latitude,
                longitude=complaint.longitude,
                department=department_for_category("pothole"),
            )
            db.add(issue)
            db.flush()
            complaint.civic_issue = issue
            complaint.category = "pothole"
            db.flush()
            return {
                "issue": issue,
                "sla_record": SimpleNamespace(due_at=None, target_hours=24),
                "duplicate_info": {"is_duplicate": False},
                "location_matched": False,
            }

        with patch("backend.routers.complaints.run_triage", side_effect=fake_triage):
            submitted = complaints.create_complaint(
                raw_text="A deep pothole blocks Demo Street.",
                language="en",
                selected_category="pothole",
                citizen_name="Demo Citizen",
                citizen_phone=None,
                latitude=12.9716,
                longitude=77.5946,
                location_text="Simulated Demo Street",
                photo_latitude=None,
                photo_longitude=None,
                photo_capture_mode="none",
                image=None,
                db=self.demo,
                current_user=self.demo_citizen,
            )

        incoming = civic_issues.list_civic_issues(
            db=self.demo,
            current_user=self.demo_admin,
        )
        self.assertIn(submitted.civic_issue_id, {issue.id for issue in incoming})
        civic_issues.assign_issue(
            submitted.civic_issue_id,
            schemas.AssignmentUpdate(assigned_to=self.demo_officer.name),
            db=self.demo,
            current_user=self.demo_admin,
        )
        civic_issues.update_status(
            submitted.civic_issue_id,
            schemas.StatusUpdate(status="in_progress", note="Private dispatch note"),
            db=self.demo,
            current_user=self.demo_admin,
        )
        civic_issues.update_status(
            submitted.civic_issue_id,
            schemas.StatusUpdate(
                status="resolved",
                note="Private inspection note",
                public_message="The simulated repair is complete and has been inspected.",
            ),
            db=self.demo,
            current_user=self.demo_admin,
        )
        citizen_view = civic_issues.get_civic_issue(
            submitted.civic_issue_id,
            self.demo,
            self.demo_citizen,
        )

        self.assertEqual(citizen_view.status, models.IssueStatus.RESOLVED.value)
        self.assertEqual(citizen_view.official_responses[0].author, "Government/Admin")
        self.assertEqual(citizen_view.official_responses[0].message, "The simulated repair is complete and has been inspected.")
        self.assertEqual(citizen_view.activity_records, [])
        self.assertEqual(self.production.query(models.CivicIssue).count(), 0)

    def test_demo_reset_cannot_delete_production_records(self):
        self.production.add(models.CivicIssue(
            category="pothole",
            representative_text="Keep live data",
        ))
        self.demo.add(models.CivicIssue(
            category="pothole",
            representative_text="Reset demo data",
        ))
        self.production.commit()
        self.demo.commit()

        with patch.object(guest_demo, "guest_demo_engine", self.demo_engine), \
             patch.object(guest_demo, "guest_demo_database_isolated", return_value=True), \
             patch.object(guest_demo, "seed_if_empty"), \
             patch.object(guest_demo, "_ensure_demo_personas"), \
             patch.object(guest_demo, "UPLOAD_DIR", Path(self.upload_dir.name)):
            guest_demo.reset_guest_demo(self.demo)

        self.assertEqual(self.demo.query(models.CivicIssue).count(), 0)
        self.assertEqual(self.production.query(models.CivicIssue).count(), 1)


if __name__ == "__main__":
    unittest.main()

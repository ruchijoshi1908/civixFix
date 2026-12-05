import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, schemas
from backend.database import Base
from backend.responsibility import assess_responsibility
from backend.routers import civic_issues, complaints


class ResponsibilityTests(unittest.TestCase):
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

    def test_missing_and_unknown_location_do_not_infer_authority(self):
        missing = assess_responsibility(None, None, "pothole")
        unknown = assess_responsibility(1.0, 1.0, "pothole")
        self.assertEqual(missing["status"], "insufficient_location_data")
        self.assertTrue(missing["manual_review_required"])
        self.assertEqual(unknown["status"], "needs_manual_review")
        self.assertIsNone(unknown["suggested_authority"])
        with self.assertRaises(ValueError):
            assess_responsibility(91, 181, "pothole")

    def test_configured_verified_mapping_requires_jurisdiction_and_ownership_source(self):
        boundary_data = {
            "type": "FeatureCollection",
            "city_slug": "bengaluru",
            "boundary_verified": True,
            "source": "Official boundary fixture",
            "source_url": "https://example.test/boundary",
            "last_verified_date": "2026-06-01",
            "features": [{
                "type": "Feature",
                "properties": {"ward": "Test Ward", "zone": "Test Zone"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [10, 10], [11, 10], [11, 11], [10, 11], [10, 10],
                    ]],
                },
            }],
        }
        rules_data = {
            "city_slug": "bengaluru",
            "rules": [{
                "city_slug": "bengaluru",
                "category": "pothole",
                "ward": "Test Ward",
                "authority": "Verified Roads Authority",
                "department": "Roads",
                "reason": "Maintenance register lists this road asset.",
                "source": "Official asset register fixture",
                "source_url": "https://example.test/assets",
                "last_verified_date": "2026-06-02",
                "ownership_verified": True,
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            boundaries_path = os.path.join(directory, "boundaries.json")
            rules_path = os.path.join(directory, "rules.json")
            with open(boundaries_path, "w", encoding="utf-8") as file:
                json.dump(boundary_data, file)
            with open(rules_path, "w", encoding="utf-8") as file:
                json.dump(rules_data, file)
            with patch.dict(os.environ, {
                "CIVICFIX_BOUNDARIES_FILE": boundaries_path,
                "CIVICFIX_RESPONSIBILITY_RULES_FILE": rules_path,
            }):
                result = assess_responsibility(10.5, 10.5, "pothole")
                rules_data["rules"][0]["ownership_verified"] = False
                with open(rules_path, "w", encoding="utf-8") as file:
                    json.dump(rules_data, file)
                uncertain = assess_responsibility(10.5, 10.5, "pothole")

        self.assertEqual(result["ward"], "Test Ward")
        self.assertEqual(result["zone"], "Test Zone")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["suggested_authority"], "Verified Roads Authority")
        self.assertEqual(result["responsible_organization"], "Verified Roads Authority")
        self.assertEqual(result["geographic_jurisdiction"], "Bengaluru, Karnataka")
        self.assertEqual(result["last_verified_date"], "2026-06-02")
        self.assertTrue(result["city_scope"]["verified"])
        self.assertTrue(any(source["used_for_match"] for source in result["source_reference"]))
        self.assertFalse(result["manual_review_required"])
        self.assertEqual(uncertain["status"], "probable_match")
        self.assertEqual(uncertain["confidence"], 0.65)
        self.assertTrue(uncertain["manual_review_required"])

    def test_boundary_for_another_city_cannot_supply_bengaluru_jurisdiction(self):
        boundary_data = {
            "type": "FeatureCollection",
            "city_slug": "mysuru",
            "boundary_verified": True,
            "source": "Another city boundary fixture",
            "features": [{
                "type": "Feature",
                "properties": {"ward": "Other City Ward"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [10, 10], [11, 10], [11, 11], [10, 11], [10, 10],
                    ]],
                },
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            boundaries_path = os.path.join(directory, "boundaries.json")
            with open(boundaries_path, "w", encoding="utf-8") as file:
                json.dump(boundary_data, file)
            with patch.dict(os.environ, {"CIVICFIX_BOUNDARIES_FILE": boundaries_path}):
                result = assess_responsibility(10.5, 10.5, "pothole")
        self.assertIsNone(result["ward"])
        self.assertIsNone(result["geographic_jurisdiction"])
        self.assertEqual(result["status"], "needs_manual_review")

    def test_verified_boundary_flag_without_cited_source_cannot_verify_authority(self):
        boundary_data = {
            "type": "FeatureCollection",
            "city_slug": "bengaluru",
            "features": [{
                "type": "Feature",
                "properties": {
                    "ward": "Uncited Ward",
                    "boundary_verified": True,
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [10, 10], [11, 10], [11, 11], [10, 11], [10, 10],
                    ]],
                },
            }],
        }
        rules_data = {
            "city_slug": "bengaluru",
            "rules": [{
                "city_slug": "bengaluru",
                "category": "pothole",
                "ward": "Uncited Ward",
                "authority": "Configured Authority",
                "department": "Roads",
                "source": "Asset register fixture",
                "ownership_verified": True,
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            boundaries_path = os.path.join(directory, "boundaries.json")
            rules_path = os.path.join(directory, "rules.json")
            with open(boundaries_path, "w", encoding="utf-8") as file:
                json.dump(boundary_data, file)
            with open(rules_path, "w", encoding="utf-8") as file:
                json.dump(rules_data, file)
            with patch.dict(os.environ, {
                "CIVICFIX_BOUNDARIES_FILE": boundaries_path,
                "CIVICFIX_RESPONSIBILITY_RULES_FILE": rules_path,
            }):
                result = assess_responsibility(10.5, 10.5, "pothole")
        self.assertEqual(result["status"], "probable_match")
        self.assertFalse(result["city_scope"]["verified"])
        self.assertTrue(result["manual_review_required"])

    def test_demo_mapping_is_explicitly_simulated(self):
        result = assess_responsibility(
            12.9716, 77.5946, "pothole",
            "Simulated Bengaluru sample location (demo only)",
            demo=True,
        )
        self.assertEqual(result["status"], "probable_match")
        self.assertTrue(result["simulated"])
        self.assertTrue(result["manual_review_required"])
        self.assertIn("simulated", result["data_source"].casefold())
        self.assertEqual(result["ward"], "Simulated Ward 01")

    def test_simulated_mapping_is_applied_only_to_demo_scoped_requests(self):
        citizen = models.User(name="Citizen", role=models.Role.CITIZEN.value)
        self.session.add(citizen)
        self.session.flush()
        payload = schemas.ResponsibilityAssessmentRequest(
            category="pothole",
            latitude=12.9716,
            longitude=77.5946,
            location="Simulated Bengaluru sample location (demo only)",
        )

        self.session.info["scope"] = "production"
        production = complaints.responsibility_assessment(payload, self.session, citizen)
        self.session.info["scope"] = "guest_demo"
        demo = complaints.responsibility_assessment(payload, self.session, citizen)

        self.assertIsNone(production["suggested_authority"])
        self.assertFalse(production["simulated"])
        self.assertEqual(demo["suggested_authority"], "Simulated BBMP Civic Works Authority")
        self.assertTrue(demo["simulated"])

    def test_admin_override_is_audited(self):
        admin = models.User(name="Admin", role=models.Role.ADMIN.value)
        issue = models.CivicIssue(
            category="pothole",
            representative_text="Pothole on a road",
            responsibility_result={
                "suggested_authority": "Suggested Authority",
                "suggested_department": "Suggested Department",
                "status": "needs_manual_review",
            },
        )
        self.session.add_all([admin, issue])
        self.session.flush()
        response = civic_issues.decide_responsibility(
            issue.id,
            schemas.ResponsibilityDecisionRequest(
                decision="override",
                authority="Corrected Authority",
                department="Corrected Department",
                reason="Verified maintenance record identifies the owner.",
                source="Verified maintenance record",
                jurisdiction="Verified district",
                service_area="Verified service area",
                local_office="Verified local office",
                source_url="https://example.test/record",
                last_verified_date="2026-06-02",
            ),
            db=self.session,
            current_user=admin,
        )
        self.assertEqual(response.responsibility_result["status"], "verified")
        self.assertEqual(response.responsibility_result["authority"], "Corrected Authority")
        self.assertEqual(response.responsibility_result["local_office"], "Verified local office")
        self.assertEqual(response.responsibility_result["last_verified_date"], "2026-06-02")
        self.assertEqual(len(response.responsibility_audit), 1)
        self.assertEqual(response.responsibility_audit[0].decision, "override")
        self.assertEqual(response.responsibility_audit[0].previous_result["status"], "needs_manual_review")
        self.assertEqual(response.responsibility_audit[0].new_result["data_source"], "Verified maintenance record")

    def test_citizen_issue_details_hide_other_reporters_and_strangers_are_blocked(self):
        owner = models.User(name="Owner", role=models.Role.CITIZEN.value)
        other = models.User(name="Other", role=models.Role.CITIZEN.value)
        issue = models.CivicIssue(category="pothole", representative_text="Pothole")
        owned = models.Complaint(citizen=owner, civic_issue=issue, raw_text="Owner report")
        private = models.Complaint(citizen=other, civic_issue=issue, raw_text="Private report")
        self.session.add_all([owner, other, issue, owned, private])
        self.session.flush()

        response = civic_issues.get_civic_issue(issue.id, self.session, owner)
        self.assertEqual([complaint.raw_text for complaint in response.complaints], ["Owner report"])
        with self.assertRaises(HTTPException) as denied:
            complaints.get_complaint(private.complaint_code, self.session, owner)
        self.assertEqual(denied.exception.status_code, 403)

    def test_internal_staff_cannot_access_civic_issue_details(self):
        worker = models.User(name="Internal Staff", role=models.Role.INTERNAL_STAFF.value)
        issue = models.CivicIssue(category="pothole", representative_text="Assigned pothole")
        self.session.add_all([worker, issue])
        self.session.flush()

        with self.assertRaises(HTTPException) as denied:
            civic_issues.get_civic_issue(issue.id, self.session, worker)
        self.assertEqual(denied.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()

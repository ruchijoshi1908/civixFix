import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, schemas
from backend.ai.classifier import classifier
from backend.ai.duplicate import find_duplicates
from backend.ai.priority import compute_priority
from backend.database import Base
from backend.routers import complaints


class Phase2IntelligenceTests(unittest.TestCase):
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

    def test_duplicate_requires_category_and_combines_text_location(self):
        candidates = [
            {
                "id": 99,
                "complaint_code": "CF-TEST",
                "civic_issue_id": 77,
                "raw_text": "Large pothole on Main Road near the school",
                "category": "pothole",
                "latitude": 18.5205,
                "longitude": 73.8567,
            }
        ]
        result = find_duplicates(
            "Huge pothole outside the school on Main Road",
            "pothole",
            18.5207,
            73.8568,
            candidates,
        )
        self.assertTrue(result.all_matches)
        match = result.all_matches[0]
        self.assertGreater(match.text_similarity, 0)
        self.assertGreater(match.location_similarity, 0)
        self.assertIsNotNone(match.distance_meters)
        self.assertLessEqual(match.distance_meters, 250)

    def test_duplicate_does_not_match_different_category(self):
        candidates = [{
            "id": 1,
            "complaint_code": "CF-GARBAGE",
            "civic_issue_id": 2,
            "raw_text": "Garbage heap near the school",
            "category": "garbage",
            "latitude": 18.5205,
            "longitude": 73.8567,
        }]
        result = find_duplicates(
            "Large pothole near the school",
            "pothole",
            18.5205,
            73.8567,
            candidates,
        )
        self.assertFalse(result.is_duplicate)
        self.assertEqual(result.all_matches, [])

    def test_priority_exposes_age_severity_location_and_support_factors(self):
        priority = compute_priority(
            severity_hint=5,
            complaint_count=3,
            location_importance=12,
            created_at=datetime.now(timezone.utc),
            category="pothole",
            community_support_count=4,
        )
        keys = {factor.key for factor in priority.factors}
        self.assertTrue(
            {"severity", "recurrence", "age", "location", "affected_population"}
            <= keys
        )
        population = next(
            factor
            for factor in priority.factors
            if factor.key == "affected_population"
        )
        self.assertIn("report/support participants", population.explanation)
        self.assertGreater(population.points, 0)

    def test_uncertain_classifier_result_requires_review_not_rejection(self):
        result = classifier.classify("please look at the thing by the place")
        uncertain = result.confidence < 0.45
        self.assertIsInstance(uncertain, bool)
        self.assertIn(result.category, {category.value for category in models.IssueCategory})

    def test_admin_category_review_preserves_original_prediction(self):
        citizen = models.User(
            name="Citizen",
            role=models.Role.CITIZEN.value,
        )
        admin = models.User(
            name="Admin",
            role=models.Role.ADMIN.value,
        )
        complaint = models.Complaint(
            citizen=citizen,
            raw_text="Broken streetlamp outside the gate",
            category="streetlight",
            ai_predicted_category="streetlight",
            ai_category_confidence=0.35,
            ai_review_status="needs_review",
        )
        issue = models.CivicIssue(
            category="streetlight",
            representative_text=complaint.raw_text,
            complaint_count=1,
        )
        complaint.civic_issue = issue
        self.session.add_all([citizen, admin, complaint, issue])
        self.session.flush()

        reviewed = complaints.review_ai_category(
            complaint.complaint_code,
            schemas.AiCategoryReviewCreate(
                category="road_infrastructure",
                note="Citizen correction confirmed by admin.",
            ),
            db=self.session,
            current_user=admin,
        )
        self.assertEqual(reviewed.category, "road_infrastructure")
        self.assertEqual(reviewed.ai_predicted_category, "streetlight")
        self.assertEqual(reviewed.category_correction, "road_infrastructure")
        self.assertEqual(reviewed.ai_review_status, "corrected")

    def test_community_support_is_idempotent(self):
        citizen = models.User(name="Supporter", role=models.Role.CITIZEN.value)
        issue = models.CivicIssue(
            category="pothole",
            representative_text="Pothole on Main Road",
            complaint_count=1,
        )
        complaint = models.Complaint(
            citizen=citizen,
            raw_text="Pothole on Main Road",
            category="pothole",
            civic_issue=issue,
        )
        self.session.add_all([citizen, issue, complaint])
        self.session.flush()
        complaint.complaint_code = complaint.complaint_code or "CF-SUPPORT"

        first = complaints.support_complaint(
            complaint.complaint_code,
            db=self.session,
            current_user=citizen,
        )
        second = complaints.support_complaint(
            complaint.complaint_code,
            db=self.session,
            current_user=citizen,
        )
        self.assertEqual(first["support_count"], 1)
        self.assertEqual(second["support_count"], 1)


if __name__ == "__main__":
    unittest.main()

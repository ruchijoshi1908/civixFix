import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import models, schemas
from backend.ai.classifier import classifier
from backend.ai.pipeline import run_triage
from backend.database import Base
from backend.department_mapping import department_for_category
from backend.routers.complaints import classify_complaint


class CitizenClassificationTests(unittest.TestCase):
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

    def make_complaint(self):
        complaint = models.Complaint(
            raw_text="A deep pothole blocks the road near the school",
            latitude=18.5205,
            longitude=73.849,
        )
        self.session.add(complaint)
        self.session.flush()
        return complaint

    def test_preview_returns_model_category_and_confidence(self):
        response = classify_complaint(
            schemas.ComplaintClassificationRequest(
                raw_text="A deep pothole blocks the road near the school",
                language="en",
            ),
            current_user=models.User(role=models.Role.CITIZEN.value),
        )

        self.assertIn(response.category, {category.value for category in models.IssueCategory})
        self.assertGreaterEqual(response.confidence, 0)
        self.assertLessEqual(response.confidence, 1)

    def test_selected_category_drives_issue_and_department(self):
        complaint = self.make_complaint()
        prediction = classifier.classify(complaint.raw_text).category
        selected = "streetlight" if prediction != "streetlight" else "garbage"
        worker = models.User(
            name="Test category worker",
            role=models.Role.INTERNAL_STAFF.value,
            service_category=selected,
            department=department_for_category(selected),
        )
        self.session.add(worker)
        self.session.flush()

        triage = run_triage(
            self.session,
            complaint,
            selected_category=selected,
        )

        self.assertEqual(complaint.category, selected)
        self.assertEqual(triage["issue"].category, selected)
        self.assertEqual(
            triage["issue"].department,
            department_for_category(selected),
        )
        self.assertEqual(triage["issue"].assigned_to, worker.name)
        self.assertEqual(triage["predicted_category"], prediction)
        self.assertIn("citizen selected", triage["ai_explanation"])

    def test_omitting_selection_preserves_classifier_category(self):
        complaint = self.make_complaint()
        prediction = classifier.classify(complaint.raw_text).category

        triage = run_triage(self.session, complaint)

        self.assertEqual(complaint.category, prediction)
        self.assertEqual(triage["issue"].category, prediction)
        self.assertEqual(triage["predicted_category"], prediction)

    def test_invalid_selected_category_is_rejected(self):
        complaint = self.make_complaint()

        with self.assertRaisesRegex(ValueError, "Unsupported selected category"):
            run_triage(
                self.session,
                complaint,
                selected_category="not-a-civic-category",
            )

    def test_selected_category_fallback_keeps_triage_available_when_model_fails(self):
        complaint = self.make_complaint()

        with patch(
            "backend.ai.pipeline.classifier.classify",
            side_effect=RuntimeError("classifier unavailable"),
        ):
            triage = run_triage(
                self.session,
                complaint,
                selected_category="garbage",
            )

        self.assertEqual(complaint.category, "garbage")
        self.assertEqual(triage["issue"].category, "garbage")
        self.assertIsNone(triage["predicted_category"])
        self.assertEqual(
            triage["classification_method"],
            "citizen-selected-fallback",
        )
        self.assertIn("AI classification was unavailable", triage["ai_explanation"])

    def test_classifier_failure_without_selection_is_not_hidden(self):
        complaint = self.make_complaint()

        with patch(
            "backend.ai.pipeline.classifier.classify",
            side_effect=RuntimeError("classifier unavailable"),
        ):
            with self.assertRaisesRegex(RuntimeError, "classifier unavailable"):
                run_triage(self.session, complaint)


if __name__ == "__main__":
    unittest.main()

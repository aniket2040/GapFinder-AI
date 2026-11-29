import unittest
from types import SimpleNamespace

from app.services.gap_engine import (
    build_revision_days,
    classify,
    revision_change_summary,
    score_responses,
)


class GapEngineTests(unittest.TestCase):
    def test_classifies_accuracy_at_plan_thresholds(self):
        self.assertEqual(classify(0.49), "weak")
        self.assertEqual(classify(0.50), "medium")
        self.assertEqual(classify(0.79), "medium")
        self.assertEqual(classify(0.80), "strong")

    def test_scores_topic_and_explains_missed_source_sections(self):
        topic = SimpleNamespace(name="Photosynthesis", exam_weight=1.5)
        responses = [
            {
                "topic_id": "topic-1",
                "is_correct": False,
                "question_text": "What occurs during the light-dependent reaction?",
                "section_title": "Light Reactions",
                "page_number": 6,
            },
            {"topic_id": "topic-1", "is_correct": True},
            {
                "topic_id": "topic-1",
                "is_correct": False,
                "question_text": "Where does the Calvin cycle take place?",
                "section_title": "Calvin Cycle",
                "page_number": 7,
            },
            {"topic_id": "topic-1", "is_correct": True},
        ]

        snapshot = score_responses(responses, {"topic-1": topic})[0]

        self.assertEqual(snapshot["accuracy"], 0.5)
        self.assertEqual(snapshot["status"], "medium")
        self.assertEqual(snapshot["priority_score"], 0.75)
        self.assertIn("Missed 2 of 4 questions on Photosynthesis", snapshot["diagnostic_reason"])
        self.assertIn("Light Reactions (p. 6)", snapshot["diagnostic_reason"])
        self.assertIn("Calvin Cycle (p. 7)", snapshot["diagnostic_reason"])

    def test_revision_days_prioritize_weak_topics_and_cap_strong_recaps(self):
        days = build_revision_days(
            [
                {"topic_id": "strong", "topic_name": "Ecology", "status": "strong", "priority_score": 10.0},
                {"topic_id": "weak", "topic_name": "Photosynthesis", "status": "weak", "priority_score": 3.0},
                {"topic_id": "medium", "topic_name": "Respiration", "status": "medium", "priority_score": 2.0},
            ],
            available_days=3,
            hours_per_day=2.0,
        )

        self.assertEqual(len(days), 3)
        self.assertLessEqual(max(sum(topic["allocated_hours"] for topic in day["topics"]) for day in days), 2.0)
        self.assertEqual(days[0]["topics"][0]["topic_id"], "weak")
        ecology_hours = sum(
            topic["allocated_hours"]
            for day in days
            for topic in day["topics"]
            if topic["topic_id"] == "strong"
        )
        self.assertLessEqual(ecology_hours, 0.5)

    def test_revision_summary_compares_mastery_and_allocated_time(self):
        previous_mastery = {
            "photosynthesis": SimpleNamespace(accuracy=0.4, status="weak")
        }
        summary = revision_change_summary(
            [{
                "topic_id": "photosynthesis",
                "topic_name": "Photosynthesis",
                "accuracy": 0.75,
                "status": "medium",
            }],
            previous_mastery,
            {"days": [{"topics": [{"topic_id": "photosynthesis", "allocated_hours": 2.0}]}]},
            {"days": [{"topics": [{"topic_id": "photosynthesis", "allocated_hours": 1.5}]}]},
        )

        self.assertIn("40% → 75% (weak → medium)", summary)
        self.assertIn("planned 2h → 1.5h", summary)


if __name__ == "__main__":
    unittest.main()

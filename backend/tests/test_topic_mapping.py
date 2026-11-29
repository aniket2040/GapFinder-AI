import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.topic_mapping import extract_exam_questions, extract_exam_year, parse_syllabus_text
from app.services.ingestion import split_text
from app.api.gapfinder import PastPaperOutput, extract_pyq_questions


class TopicMappingTests(unittest.TestCase):
    def test_syllabus_parser_builds_units_topics_and_subtopics(self):
        tree = parse_syllabus_text(
            "Unit 1: Cell Biology\n"
            "1. Cell Structure\n"
            "1.1 Nucleus\n"
            "1.2 Cell Membrane\n"
            "Unit 2: Ecology\n"
            "1. Ecosystems\n"
        )

        self.assertEqual([node["name"] for node in tree], ["Cell Biology", "Ecology"])
        self.assertEqual(tree[0]["children"][0]["name"], "Cell Structure")
        self.assertEqual(
            [node["name"] for node in tree[0]["children"][0]["children"]],
            ["Nucleus", "Cell Membrane"],
        )
        self.assertEqual(tree[1]["children"][0]["name"], "Ecosystems")

    def test_question_extractor_deduplicates_and_extracts_year(self):
        questions = extract_exam_questions(
            "Past Paper 2024\n"
            "1. Explain the role of the nucleus in a cell. (2 marks)\n"
            "2. Define an ecosystem and give one example.\n"
        )

        self.assertEqual(len(questions), 2)
        self.assertNotIn("2 marks", questions[0])
        self.assertEqual(extract_exam_year("Biology Paper 2024"), "2024")

    def test_chunker_preserves_heading_lines_for_parsing(self):
        syllabus = "Unit 1: Cells\n1. Cell Structure\n1.1 Nucleus"
        pieces = split_text(syllabus, target_words=100, overlap_words=1)

        self.assertIn("\n", pieces[0])
        self.assertEqual(parse_syllabus_text(pieces[0])[0]["name"], "Cells")

    def test_pyq_extractor_uses_deterministic_parser_without_gemini_key(self):
        with patch("app.api.gapfinder.settings.GEMINI_API_KEY", ""):
            questions = asyncio.run(
                extract_pyq_questions("1. Explain the role of the nucleus in a cell.")
            )

        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0].question_text, "Explain the role of the nucleus in a cell.")
        self.assertIsInstance(PastPaperOutput(questions=questions), PastPaperOutput)

    def test_pyq_extractor_validates_gemini_json(self):
        response = SimpleNamespace(text='{"questions":[{"question_text":"Explain cell division.","exam_year":"2024","marks":2}]}')
        model = SimpleNamespace(generate_content=lambda *args, **kwargs: response)
        with (
            patch("app.api.gapfinder.settings.GEMINI_API_KEY", "configured-test-key"),
            patch("app.api.gapfinder.genai.configure"),
            patch("app.api.gapfinder.genai.GenerativeModel", return_value=model),
        ):
            questions = asyncio.run(extract_pyq_questions("Source exam question"))

        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0].exam_year, "2024")
        self.assertEqual(questions[0].marks, 2)


if __name__ == "__main__":
    unittest.main()

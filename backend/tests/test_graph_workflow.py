import unittest
from unittest.mock import AsyncMock, patch

from app.api.gapfinder import run_graph
from app.graph.state import GapFinderState
from app.graph.workflow import citation_retry_route, verify_citations


class SessionContext:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return False


def quiz_state() -> GapFinderState:
    return {
        "task": "generate_quiz",
        "user_id": "student-1",
        "retrieved_chunks": [{
            "chunk_id": "chunk-valid",
            "content": "Cell division source material.",
            "source_file": "notes.txt",
            "page_number": 2,
            "section_title": "Cell Division",
            "similarity": 0.9,
        }],
        "rag_inspector": {},
        "citation_retries": 0,
    }


class GraphWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_citation_routes_one_retry_then_accepts_valid_citation(self):
        state = quiz_state()
        generated = 0

        async def generate(current_state):
            nonlocal generated
            generated += 1
            chunk_id = "chunk-invalid" if generated == 1 else "chunk-valid"
            current_state["output"] = {
                "questions": [{"question": "Question?", "chunk_id": chunk_id}]
            }
            return current_state

        with (
            patch("app.api.gapfinder.build_gapfinder_graph", return_value=None),
            patch("app.api.gapfinder.AsyncSessionLocal", return_value=SessionContext()),
            patch("app.api.gapfinder.retrieve_chunks", new=AsyncMock(side_effect=lambda s, c: s)),
            patch("app.api.gapfinder.generate_output", new=AsyncMock(side_effect=generate)),
        ):
            result = await run_graph(state)

        self.assertEqual(generated, 2)
        self.assertEqual(result["citation_retries"], 1)
        self.assertFalse(result["retry_generation"])
        self.assertEqual(result["output"]["questions"][0]["citation"]["source_file"], "notes.txt")
        self.assertEqual(citation_retry_route({"retry_generation": True}), "retry")
        self.assertEqual(citation_retry_route({"retry_generation": False}), "done")

    async def test_exhausted_retry_removes_unverified_quiz_questions(self):
        state = quiz_state()
        state["citation_retries"] = 1
        state["output"] = {"questions": [{"question": "Question?", "chunk_id": "missing"}]}

        result = await verify_citations(state)

        self.assertFalse(result["retry_generation"])
        self.assertEqual(result["output"]["questions"], [])
        self.assertEqual(result["rag_inspector"]["verification"]["invalid_citations"], ["missing"])

    async def test_exhausted_retry_replaces_uncited_explanation(self):
        state = quiz_state()
        state["task"] = "explain_topic"
        state["citation_retries"] = 1
        state["output"] = {"answer": "Unsupported answer.", "citations": ["missing"]}

        result = await verify_citations(state)

        self.assertEqual(
            result["output"]["answer"],
            "Unable to provide a response with verified citations from your uploaded material.",
        )
        self.assertEqual(result["output"]["citations"], [])

    async def test_explanation_without_citations_triggers_retry(self):
        state = quiz_state()
        state["task"] = "explain_topic"
        state["output"] = {"answer": "An answer without a source.", "citations": []}

        result = await verify_citations(state)

        self.assertTrue(result["retry_generation"])
        self.assertEqual(result["citation_retries"], 1)
        self.assertTrue(result["rag_inspector"]["verification"]["missing_citations"])


if __name__ == "__main__":
    unittest.main()

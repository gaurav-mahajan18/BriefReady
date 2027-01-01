"""Offline contract tests for BriefReady's structured AI boundary."""

import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.validator import validate_analysis_response
from backend.ai_service import _build_prompt, _parse_response, analyze_message


class AIServiceContractTests(unittest.TestCase):
    def test_prompt_separates_functional_scope_from_metadata(self):
        prompt = _build_prompt("Build a website and launch in six weeks with a budget of $10,000.")
        self.assertIn("Keep project metadata out of CONFIRMED", prompt)
        self.assertIn("Timeline, budget, audience", prompt)
        self.assertIn("Populate every BRIEF field", prompt)

    def test_short_request_prompt_requires_missing_and_unclear_separation(self):
        prompt = _build_prompt("Build a website soon.")
        self.assertIn("UNCLEAR is only for a vague or ambiguous phrase", prompt)
        self.assertIn("MISSING is only for information absent from the source", prompt)
        self.assertIn("Do not duplicate questions", prompt)

    def test_example_requests_fixture_contains_all_requested_scenarios(self):
        fixture = json.loads(Path(__file__).with_name("example_requests.json").read_text(encoding="utf-8"))
        names = {item["name"] for item in fixture}
        self.assertEqual(
            names,
            {
                "e-commerce request",
                "mobile application request",
                "website redesign request",
                "vague business request",
            },
        )

    def test_valid_structured_output_is_accepted(self):
        analysis = {
            "confirmed": [{"title": "Mobile app", "source_phrase": "Build a mobile app", "status": "Verified"}],
            "unclear": [{"phrase": "soon", "explanation": "No date is stated.", "clarification_required": "What is the target launch date?"}],
            "missing": [{"field": "Budget", "status": "To be confirmed", "importance": "High"}],
            "questions": [{"question": "What is the target launch date?", "priority": "High"}],
            "brief": {"title": "App", "overview": "Build an app.", "scope": "Mobile app", "requirements": "Not stated", "timeline": "To be confirmed", "assumptions": "Not stated", "pending_information": "Budget"},
            "checklist": [{"label": "Confirm launch date"}],
        }
        self.assertEqual(validate_analysis_response("Build a mobile app soon", analysis), analysis)

    def test_duplicate_questions_are_rejected(self):
        analysis = {
            "confirmed": [], "unclear": [], "missing": [],
            "questions": [{"question": "What is the budget?", "priority": "High"}, {"question": "What is the budget?", "priority": "Medium"}],
            "brief": {"title": "Project", "overview": "Not stated", "scope": "Not stated", "requirements": "Not stated", "timeline": "To be confirmed", "assumptions": "Not stated", "pending_information": "Budget"},
            "checklist": [],
        }
        with self.assertRaises(ValueError):
            validate_analysis_response("A project needs a budget.", analysis)

    def test_malformed_gemini_json_is_retried_once(self):
        valid_response = {
            "confirmed": [], "unclear": [], "missing": [], "questions": [],
            "brief": {"title": "Project", "overview": "Not stated", "scope": "Not stated", "requirements": "Not stated", "timeline": "To be confirmed", "assumptions": "Not stated", "pending_information": "Not stated"},
            "checklist": [],
        }

        class FakeClient:
            attempts = 0

            def __init__(self, **_kwargs):
                self.models = self

            def generate_content(self, **_kwargs):
                FakeClient.attempts += 1
                if FakeClient.attempts == 1:
                    return types.SimpleNamespace(text="not-json", parsed=None)
                return types.SimpleNamespace(text=json.dumps(valid_response), parsed=None)

            def close(self):
                pass

        fake_genai = types.ModuleType("google.genai")
        fake_genai.Client = FakeClient
        fake_types = types.ModuleType("google.genai.types")
        fake_types.HttpOptions = lambda **kwargs: kwargs
        fake_types.GenerateContentConfig = lambda **kwargs: kwargs
        fake_google = types.ModuleType("google")
        fake_google.genai = fake_genai

        with patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types}), patch.dict(os.environ, {"GEMINI_API_KEY": "test-only"}):
            result = analyze_message("A vague project request")

        self.assertEqual(result, valid_response)
        self.assertEqual(FakeClient.attempts, 2)

    def test_response_parser_accepts_fences_extra_text_and_candidate_parts(self):
        valid_response = {"confirmed": []}
        fenced = types.SimpleNamespace(text='Here is the result:\n```json\n{"confirmed": []}\n```\nDone', parsed=None)
        self.assertEqual(_parse_response(fenced), valid_response)

        part = types.SimpleNamespace(text='{"confirmed": []}')
        candidate = types.SimpleNamespace(content=types.SimpleNamespace(parts=[part]))
        candidate_response = types.SimpleNamespace(text=None, parsed=None, candidates=[candidate])
        self.assertEqual(_parse_response(candidate_response), valid_response)

    def test_short_gym_request_returns_all_six_sections(self):
        valid_response = {
            "confirmed": [{"title": "Gym app", "source_phrase": "a simple app for my gym", "status": "Verified"}],
            "unclear": [],
            "missing": [{"field": "Budget", "status": "To be confirmed", "importance": "High"}],
            "questions": [{"question": "What is the budget?", "priority": "High"}],
            "brief": {
                "title": "Gym app",
                "overview": "A simple app for the gym.",
                "scope": "A simple app for the gym.",
                "requirements": "A simple app for the gym.",
                "timeline": "To be confirmed",
                "assumptions": "Not stated",
                "pending_information": "Budget",
            },
            "checklist": [{"label": "Define the gym app scope"}],
        }

        class FakeClient:
            def __init__(self, **_kwargs):
                self.models = self

            def generate_content(self, **_kwargs):
                return types.SimpleNamespace(text="```json\n" + json.dumps(valid_response) + "\n```", parsed=None)

            def close(self):
                pass

        fake_genai = types.ModuleType("google.genai")
        fake_genai.Client = FakeClient
        fake_types = types.ModuleType("google.genai.types")
        fake_types.HttpOptions = lambda **kwargs: kwargs
        fake_types.GenerateContentConfig = lambda **kwargs: kwargs
        fake_google = types.ModuleType("google")
        fake_google.genai = fake_genai

        with patch.dict(sys.modules, {"google": fake_google, "google.genai": fake_genai, "google.genai.types": fake_types}), patch.dict(os.environ, {"GEMINI_API_KEY": "test-only"}):
            result = analyze_message("I need a simple app for my gym")

        self.assertEqual(set(result), {"confirmed", "unclear", "missing", "questions", "brief", "checklist"})
        self.assertEqual(result, valid_response)


if __name__ == "__main__":
    unittest.main()

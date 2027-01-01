"""Requirement verification tests."""

import unittest

from backend.validator import AnalysisValidationError, validate_analysis_response


SOURCE = "We need a premium website for Northstar Coffee. Please launch before the summer menu."


def valid_analysis():
    return {
        "confirmed": [
            {"title": "Premium website", "source_phrase": "  WE NEED a premium   website ", "status": "Verified"}
        ],
        "unclear": [],
        "missing": [{"field": "Budget", "status": "To be confirmed", "importance": "High"}],
        "questions": [{"question": "What is the budget?", "priority": "High"}],
        "brief": {
            "title": "Northstar Coffee website",
            "overview": "A premium website for Northstar Coffee.",
            "scope": "Website design and build.",
            "requirements": "Premium direction.",
            "timeline": "Before the summer menu.",
            "assumptions": "Not stated",
            "pending_information": "Budget",
        },
        "checklist": [{"label": "Confirm budget"}],
    }


class RequirementVerificationTests(unittest.TestCase):
    def test_food_delivery_request_preserves_all_six_sections(self):
        source = (
            "We need a food delivery website where customers can browse restaurants, view menus, "
            "add food items to their cart, and place orders. Users should be able to track their "
            "orders and make online payments. Restaurant owners should manage menus and incoming "
            "orders. Admins should manage users, restaurants, and platform activity. We want to "
            "launch the website within 3 months, but the budget, payment gateway, and exact features "
            "are not finalized."
        )
        analysis = {
            "confirmed": [
                {"title": "Food delivery website", "source_phrase": "a food delivery website", "status": "Verified"},
                {"title": "Browse restaurants", "source_phrase": "browse restaurants", "status": "Verified"},
                {"title": "View menus", "source_phrase": "view menus", "status": "Verified"},
                {"title": "Place orders", "source_phrase": "place orders", "status": "Verified"},
                {"title": "Track orders", "source_phrase": "track their orders", "status": "Verified"},
                {"title": "Online payments", "source_phrase": "make online payments", "status": "Verified"},
            ],
            "unclear": [{
                "phrase": "exact features are not finalized",
                "explanation": "The final feature scope is undecided.",
                "clarification_required": "Which exact features should be included in the launch scope?",
            }],
            "missing": [
                {"field": "Budget", "status": "To be confirmed", "importance": "High"},
                {"field": "Payment gateway", "status": "To be confirmed", "importance": "High"},
            ],
            "questions": [
                {"question": "What budget should the project target?", "priority": "High"},
                {"question": "Which payment gateway should be integrated?", "priority": "High"},
                {"question": "Which exact features are required for launch?", "priority": "Medium"},
            ],
            "brief": {
                "title": "Food delivery website",
                "overview": "A food delivery website for customers, restaurant owners, and admins.",
                "scope": "Restaurant discovery, menus, carts, ordering, tracking, payments, and administration.",
                "requirements": "Customers browse restaurants, view menus, add items, place and track orders, and pay online.",
                "timeline": "Within 3 months.",
                "assumptions": "Not stated",
                "pending_information": "Budget; payment gateway; exact features",
            },
            "checklist": [{"label": "Build the food delivery website"}],
        }
        result = validate_analysis_response(source, analysis)
        self.assertEqual(set(result), {"confirmed", "unclear", "missing", "questions", "brief", "checklist"})
        self.assertEqual({item["field"] for item in result["missing"]}, {"Budget", "Payment gateway"})

    def test_online_learning_request_accepts_mentioned_unfinalized_fields(self):
        source = (
            "We need an online learning platform where students can browse courses, enroll in courses, "
            "watch lessons, track their progress, and complete quizzes. Instructors should create courses, "
            "upload lessons, and manage student enrollments. Administrators should manage users, instructors, "
            "courses, and platform activity. The platform should launch within 4 months, but the budget, "
            "payment gateway, and exact course categories are not finalized."
        )
        analysis = {
            "confirmed": [{"title": "Online learning platform", "source_phrase": "an online learning platform", "status": "Verified"}],
            "unclear": [{
                "phrase": "exact course categories are not finalized",
                "explanation": "The categories have not been decided.",
                "clarification_required": "Which course categories should launch?",
            }],
            "missing": [
                {"field": "Budget", "status": "To be confirmed", "importance": "High"},
                {"field": "Payment gateway", "status": "To be confirmed", "importance": "High"},
                {"field": "Exact course categories", "status": "To be confirmed", "importance": "Medium"},
            ],
            "questions": [{"question": "What is the project budget?", "priority": "High"}],
            "brief": {
                "title": "Online learning platform",
                "overview": "An online learning platform for students, instructors, and administrators.",
                "scope": "Course discovery, enrollment, lessons, progress, quizzes, and administration.",
                "requirements": "Students browse and complete courses while instructors manage course content.",
                "timeline": "Within 4 months.",
                "assumptions": "Not stated",
                "pending_information": "Budget; payment gateway; exact course categories",
            },
            "checklist": [{"label": "Build the online learning platform"}],
        }
        result = validate_analysis_response(source, analysis)
        self.assertEqual(len(result["missing"]), 3)
        self.assertEqual(set(result), {"confirmed", "unclear", "missing", "questions", "brief", "checklist"})

    def test_topic_mention_without_value_remains_missing(self):
        analysis = valid_analysis()
        analysis["missing"] = [{"field": "Budget", "status": "To be confirmed", "importance": "High"}]
        validate_analysis_response("We need a premium website with a budget and a payment gateway.", analysis)

    def test_explicit_unknown_value_remains_missing(self):
        analysis = valid_analysis()
        analysis["missing"] = [{"field": "Budget", "status": "To be confirmed", "importance": "High"}]
        validate_analysis_response("We need a premium website. The budget is unknown.", analysis)

    def test_valid_source_phrase_matches_case_and_whitespace_normalization(self):
        result = validate_analysis_response(SOURCE, valid_analysis())
        self.assertEqual(result["confirmed"][0]["status"], "Verified")

    def test_invalid_source_phrase_is_rejected(self):
        analysis = valid_analysis()
        analysis["confirmed"][0]["source_phrase"] = "We need a mobile app"
        with self.assertRaisesRegex(AnalysisValidationError, "does not appear"):
            validate_analysis_response(SOURCE, analysis)

    def test_missing_source_phrase_is_rejected(self):
        analysis = valid_analysis()
        del analysis["confirmed"][0]["source_phrase"]
        with self.assertRaises(AnalysisValidationError):
            validate_analysis_response(SOURCE, analysis)

    def test_unclear_phrase_must_also_be_grounded_in_the_source(self):
        analysis = valid_analysis()
        analysis["unclear"] = [{
            "phrase": "launch before the summer menu",
            "explanation": "The exact date is not stated.",
            "clarification_required": "What is the target launch date?",
        }]
        validate_analysis_response(SOURCE, analysis)

    def test_missing_requirement_requires_exact_status(self):
        analysis = valid_analysis()
        analysis["missing"][0]["status"] = "Unknown"
        with self.assertRaisesRegex(AnalysisValidationError, "To be confirmed"):
            validate_analysis_response(SOURCE, analysis)

    def test_field_with_concrete_value_cannot_be_classified_as_missing(self):
        analysis = valid_analysis()
        analysis["missing"] = [{"field": "Budget", "status": "To be confirmed", "importance": "High"}]
        with self.assertRaisesRegex(AnalysisValidationError, "has a value explicitly stated"):
            validate_analysis_response("We need a premium website. The budget is $10,000.", analysis)

    def test_undecided_budget_is_still_missing(self):
        analysis = valid_analysis()
        analysis["missing"] = [{"field": "Budget", "status": "To be confirmed", "importance": "High"}]
        validate_analysis_response("We need a premium website. The budget is undecided.", analysis)

    def test_not_finalized_payment_gateway_is_still_missing(self):
        analysis = valid_analysis()
        analysis["confirmed"] = [{"title": "Shop", "source_phrase": "Build a shop", "status": "Verified"}]
        analysis["missing"] = [{"field": "Payment gateway", "status": "To be confirmed", "importance": "High"}]
        validate_analysis_response("Build a shop. The payment gateway is not finalized.", analysis)

    def test_undecided_value_cannot_be_confirmed(self):
        analysis = valid_analysis()
        analysis["confirmed"] = [{
            "title": "Budget",
            "source_phrase": "The budget is undecided",
            "status": "Verified",
        }]
        with self.assertRaisesRegex(AnalysisValidationError, "cannot be confirmed"):
            validate_analysis_response("We need a website. The budget is undecided.", analysis)

    def test_undecided_exact_features_can_be_unclear(self):
        analysis = valid_analysis()
        analysis["confirmed"] = [{"title": "App", "source_phrase": "Build an app", "status": "Verified"}]
        analysis["unclear"] = [{
            "phrase": "exact features are undecided",
            "explanation": "The feature scope has not been finalized.",
            "clarification_required": "Which exact features should be included?",
        }]
        validate_analysis_response("Build an app; exact features are undecided.", analysis)

    def test_malformed_json_is_rejected(self):
        with self.assertRaisesRegex(AnalysisValidationError, "valid JSON"):
            validate_analysis_response(SOURCE, "{not valid json")

    def test_incomplete_response_is_rejected(self):
        analysis = valid_analysis()
        del analysis["checklist"]
        with self.assertRaisesRegex(AnalysisValidationError, "incomplete"):
            validate_analysis_response(SOURCE, analysis)

    def test_duplicate_requirements_are_rejected(self):
        analysis = valid_analysis()
        analysis["confirmed"].append({
            "title": "Premium website",
            "source_phrase": "We need a premium website",
            "status": "Verified",
        })
        with self.assertRaisesRegex(AnalysisValidationError, "Duplicate confirmed"):
            validate_analysis_response(SOURCE, analysis)

    def test_invalid_priority_is_rejected(self):
        analysis = valid_analysis()
        analysis["questions"][0]["priority"] = "Urgent"
        with self.assertRaisesRegex(AnalysisValidationError, "High, Medium, or Low"):
            validate_analysis_response(SOURCE, analysis)


if __name__ == "__main__":
    unittest.main()

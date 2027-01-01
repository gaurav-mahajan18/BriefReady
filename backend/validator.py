"""Input and AI-output validation for BriefReady.

This module deliberately contains no prompt construction or provider calls. It
is the independent verification boundary between an LLM response and an API
response shown to a user.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any


MAX_MESSAGE_LENGTH = 10_000
PRIORITIES = {"High", "Medium", "Low"}
TOP_LEVEL_FIELDS = {"confirmed", "unclear", "missing", "questions", "brief", "checklist"}
BRIEF_FIELDS = {"title", "overview", "scope", "requirements", "timeline", "assumptions", "pending_information"}


class AnalysisValidationError(ValueError):
    """Raised when an AI response cannot be safely presented as analysis."""


@dataclass(frozen=True)
class ValidationResult:
    """Validated request data or a client-facing validation error."""

    message: str | None = None
    error: str | None = None

    @property
    def is_valid(self) -> bool:
        return self.error is None


def normalize_for_match(value: str) -> str:
    """Normalize only whitespace and case for source phrase matching."""
    return re.sub(r"\s+", " ", value).strip().casefold()


def validate_analyze_payload(payload: Any) -> ValidationResult:
    """Validate the JSON body accepted by POST /api/analyze."""
    if not isinstance(payload, dict):
        return ValidationResult(error="Request body must be a JSON object.")

    message = payload.get("message")
    if not isinstance(message, str):
        return ValidationResult(error="The 'message' field must be a string.")

    normalized_message = message.strip()
    if not normalized_message:
        return ValidationResult(error="The 'message' field cannot be empty.")

    if len(normalized_message) > MAX_MESSAGE_LENGTH:
        return ValidationResult(
            error=f"The 'message' field must be {MAX_MESSAGE_LENGTH:,} characters or fewer."
        )

    return ValidationResult(message=normalized_message)


def _require_object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AnalysisValidationError(f"'{name}' must be an object.")
    return value


def _require_list(value: Any, name: str) -> list[Any]:
    if not isinstance(value, list):
        raise AnalysisValidationError(f"'{name}' must be an array.")
    return value


def _require_string(item: dict[str, Any], field: str, context: str) -> str:
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise AnalysisValidationError(f"'{context}.{field}' must be a non-empty string.")
    return value


def _reject_extra_fields(item: dict[str, Any], allowed: set[str], context: str) -> None:
    extras = set(item) - allowed
    if extras:
        raise AnalysisValidationError(f"'{context}' contains unexpected fields: {sorted(extras)}.")


def _parse_analysis_response(response: Any) -> dict[str, Any]:
    if response is None or response == "":
        raise AnalysisValidationError("AI response is empty.")
    if isinstance(response, str):
        try:
            response = json.loads(response)
        except json.JSONDecodeError as exc:
            raise AnalysisValidationError("AI response is not valid JSON.") from exc
    if not isinstance(response, dict):
        raise AnalysisValidationError("AI response must be a JSON object.")
    return response


def _verify_source_phrase(source_message: str, phrase: str, context: str) -> None:
    normalized_source = normalize_for_match(source_message)
    normalized_phrase = normalize_for_match(phrase)
    if not normalized_phrase or normalized_phrase not in normalized_source:
        raise AnalysisValidationError(
            f"'{context}' is unsupported: its source phrase does not appear in the original message."
        )


_UNDECIDED_VALUE = re.compile(
    r"\b(?:undecided|not\s+(?:yet\s+)?(?:decided|finali[sz]ed|known|specified)|"
    r"unknown|tbd|to\s+be\s+determined|not\s+set|pending)\b",
    re.IGNORECASE,
)


def _source_sentence_containing(source_message: str, value: str) -> str | None:
    """Return the source sentence containing value, if it occurs verbatim."""
    match = re.search(re.escape(value), source_message, flags=re.IGNORECASE)
    if not match:
        return None
    start = max(
        source_message.rfind(char, 0, match.start()) for char in ".!?\n"
    ) + 1
    ends = [source_message.find(char, match.end()) for char in ".!?\n"]
    ends = [end for end in ends if end >= 0]
    end = min(ends, default=len(source_message))
    return source_message[start:end]


def _has_undecided_value(source_message: str, value: str) -> bool:
    sentence = _source_sentence_containing(source_message, value)
    if not sentence:
        return False
    value_match = re.search(re.escape(value), sentence, flags=re.IGNORECASE)
    if not value_match:
        return False
    before = sentence[:value_match.start()]
    after = sentence[value_match.end():]
    # Require the uncertainty marker to be attached to this value, rather than
    # merely appearing elsewhere in a sentence with an unrelated requirement.
    attached_after = re.match(
        r"(?:(?:is|are|was|were|=|:)\s*)?(?:still\s+)?" + _UNDECIDED_VALUE.pattern,
        after.lstrip(),
        flags=re.IGNORECASE,
    )
    attached_before = re.search(
        _UNDECIDED_VALUE.pattern + r"\s+(?:for\s+)?$",
        before,
        flags=re.IGNORECASE,
    )
    if attached_after or attached_before or _UNDECIDED_VALUE.search(value):
        return True

    # A single uncertainty clause can apply to a coordinated field list, e.g.
    # "the budget, payment gateway, and exact features are not finalized".
    uncertainty = _UNDECIDED_VALUE.search(after)
    if uncertainty:
        between = after[:uncertainty.start()]
        return bool(re.match(r"\s*(?:,|and|or)(?:\s|$)", between, flags=re.IGNORECASE))
    return False


def _has_concrete_value(source_message: str, field: str) -> bool:
    """Return whether the source gives this field a concrete value.

    The field label itself is never evidence of a value. This deliberately
    recognizes only an explicit value assignment, leaving topic mentions,
    questions, and generic statements such as "we need a budget" missing.
    """
    sentence = _source_sentence_containing(source_message, field)
    if not sentence or _has_undecided_value(source_message, field):
        return False
    match = re.search(re.escape(field), sentence, flags=re.IGNORECASE)
    if not match:
        return False
    after = sentence[match.end():]
    assignment = re.match(
        r"\s*(?:is|are|was|were|will\s+be|equals|=|:)\s*(.+?)\s*$",
        after,
        flags=re.IGNORECASE,
    )
    if assignment:
        value = assignment.group(1).strip(" .;,")
        return bool(value) and not _UNDECIDED_VALUE.search(value)
    value_of = re.match(r"\s+of\s+(.+?)\s*$", after, flags=re.IGNORECASE)
    if value_of:
        value = value_of.group(1).strip(" .;,")
        return bool(value) and not _UNDECIDED_VALUE.search(value)
    return False


def _verify_missing_field_has_no_concrete_value(source_message: str, field: str, context: str) -> None:
    """Reject missing labels only when their concrete value is stated."""
    if _has_concrete_value(source_message, field):
        raise AnalysisValidationError(
            f"'{context}' is invalid: the missing field has a value explicitly stated in the original message."
        )


def validate_analysis_response(original_message: str, response: Any) -> dict[str, Any]:
    """Validate and verify an AI analysis against the original client message.

    Unsupported confirmed claims are rejected, never moved to another category
    or rewritten into a verified requirement.
    """
    if not isinstance(original_message, str) or not original_message.strip():
        raise AnalysisValidationError("Original client message is empty.")

    analysis = _parse_analysis_response(response)
    if set(analysis) != TOP_LEVEL_FIELDS:
        missing = TOP_LEVEL_FIELDS - set(analysis)
        extra = set(analysis) - TOP_LEVEL_FIELDS
        details = []
        if missing:
            details.append(f"missing {sorted(missing)}")
        if extra:
            details.append(f"unexpected {sorted(extra)}")
        raise AnalysisValidationError(f"AI response has an incomplete or invalid shape ({', '.join(details)}).")

    confirmed = _require_list(analysis["confirmed"], "confirmed")
    unclear = _require_list(analysis["unclear"], "unclear")
    missing = _require_list(analysis["missing"], "missing")
    questions = _require_list(analysis["questions"], "questions")
    checklist = _require_list(analysis["checklist"], "checklist")
    brief = _require_object(analysis["brief"], "brief")

    confirmed_keys: set[str] = set()
    confirmed_phrases: set[str] = set()
    for index, raw_item in enumerate(confirmed):
        context = f"confirmed[{index}]"
        item = _require_object(raw_item, context)
        _reject_extra_fields(item, {"title", "source_phrase", "status"}, context)
        title = _require_string(item, "title", context)
        phrase = _require_string(item, "source_phrase", context)
        status = _require_string(item, "status", context)
        if status != "Verified":
            raise AnalysisValidationError(f"'{context}.status' must be 'Verified'.")
        _verify_source_phrase(original_message, phrase, context)
        if _has_undecided_value(original_message, phrase) or _has_undecided_value(original_message, title):
            raise AnalysisValidationError(
                f"'{context}' is invalid: an unknown or undecided value cannot be confirmed."
            )
        title_key = normalize_for_match(title)
        phrase_key = normalize_for_match(phrase)
        if title_key in confirmed_keys or phrase_key in confirmed_phrases:
            raise AnalysisValidationError(f"Duplicate confirmed requirement at '{context}'.")
        confirmed_keys.add(title_key)
        confirmed_phrases.add(phrase_key)

    unclear_phrases: set[str] = set()
    for index, raw_item in enumerate(unclear):
        context = f"unclear[{index}]"
        item = _require_object(raw_item, context)
        _reject_extra_fields(item, {"phrase", "explanation", "clarification_required"}, context)
        phrase = _require_string(item, "phrase", context)
        _require_string(item, "explanation", context)
        _require_string(item, "clarification_required", context)
        _verify_source_phrase(original_message, phrase, context)
        phrase_key = normalize_for_match(phrase)
        if phrase_key in unclear_phrases or phrase_key in confirmed_phrases:
            raise AnalysisValidationError(f"Duplicate requirement phrase at '{context}'.")
        unclear_phrases.add(phrase_key)

    missing_fields: set[str] = set()
    for index, raw_item in enumerate(missing):
        context = f"missing[{index}]"
        item = _require_object(raw_item, context)
        _reject_extra_fields(item, {"field", "status", "importance"}, context)
        field = _require_string(item, "field", context)
        status = _require_string(item, "status", context)
        importance = _require_string(item, "importance", context)
        if status != "To be confirmed":
            raise AnalysisValidationError(f"'{context}.status' must be 'To be confirmed'.")
        if importance not in PRIORITIES:
            raise AnalysisValidationError(f"'{context}.importance' must be High, Medium, or Low.")
        _verify_missing_field_has_no_concrete_value(original_message, field, context)
        field_key = normalize_for_match(field)
        if field_key in missing_fields:
            raise AnalysisValidationError(f"Duplicate missing field at '{context}'.")
        missing_fields.add(field_key)

    question_keys: set[str] = set()
    for index, raw_item in enumerate(questions):
        context = f"questions[{index}]"
        item = _require_object(raw_item, context)
        _reject_extra_fields(item, {"question", "priority"}, context)
        question = _require_string(item, "question", context)
        priority = _require_string(item, "priority", context)
        if priority not in PRIORITIES:
            raise AnalysisValidationError(f"'{context}.priority' must be High, Medium, or Low.")
        question_key = normalize_for_match(question)
        if question_key in question_keys:
            raise AnalysisValidationError(f"Duplicate question at '{context}'.")
        question_keys.add(question_key)

    _reject_extra_fields(brief, BRIEF_FIELDS, "brief")
    for field in BRIEF_FIELDS:
        _require_string(brief, field, "brief")

    checklist_labels: set[str] = set()
    for index, raw_item in enumerate(checklist):
        context = f"checklist[{index}]"
        item = _require_object(raw_item, context)
        _reject_extra_fields(item, {"label"}, context)
        label = _require_string(item, "label", context)
        label_key = normalize_for_match(label)
        if label_key in checklist_labels:
            raise AnalysisValidationError(f"Duplicate checklist item at '{context}'.")
        checklist_labels.add(label_key)

    return analysis

"""Reliable Gemini-backed structured extraction for BriefReady."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from backend.validator import AnalysisValidationError, validate_analysis_response


PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

logger = logging.getLogger(__name__)
logger.info(
    "Gemini configuration loaded: key_present=%s env_path=%s",
    bool(os.getenv("GEMINI_API_KEY")),
    PROJECT_ROOT / ".env",
)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
REQUEST_TIMEOUT_MS = 30_000
MAX_OUTPUT_RETRIES = 1
MAX_PROVIDER_RETRIES = 1
PRIORITIES = {"High", "Medium", "Low"}


class AIServiceError(RuntimeError):
    """Base class for safe, expected AI service failures."""


class AIServiceNotConfiguredError(AIServiceError):
    """Raised when the Gemini credential or SDK is absent."""


class AIServiceTimeoutError(AIServiceError):
    """Raised when the Gemini request exceeds its timeout."""


class AIServiceMalformedResponseError(AIServiceError):
    """Raised when Gemini cannot produce the required output contract."""

    def __init__(self, reason: str = "invalid structured output"):
        # Validation errors contain only schema paths/status names. Keep the
        # diagnostic bounded and single-line before it reaches logs/API output.
        safe_reason = " ".join(str(reason).split())[:240] or "invalid structured output"
        self.reason = safe_reason
        super().__init__(f"Gemini returned invalid structured output: {safe_reason}")


OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["confirmed", "unclear", "missing", "questions", "brief", "checklist"],
    "properties": {
        "confirmed": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "source_phrase", "status"],
                "properties": {
                    "title": {"type": "string"},
                    "source_phrase": {"type": "string"},
                    "status": {"type": "string", "enum": ["Verified"]},
                },
            },
        },
        "unclear": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["phrase", "explanation", "clarification_required"],
                "properties": {
                    "phrase": {"type": "string"},
                    "explanation": {"type": "string"},
                    "clarification_required": {"type": "string"},
                },
            },
        },
        "missing": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "status", "importance"],
                "properties": {
                    "field": {"type": "string"},
                    "status": {"type": "string", "enum": ["To be confirmed"]},
                    "importance": {"type": "string", "enum": ["High", "Medium", "Low"]},
                },
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["question", "priority"],
                "properties": {
                    "question": {"type": "string"},
                    "priority": {"type": "string", "enum": ["High", "Medium", "Low"]},
                },
            },
        },
        "brief": {
            "type": "object",
            "additionalProperties": False,
            "required": ["title", "overview", "scope", "requirements", "timeline", "assumptions", "pending_information"],
            "properties": {
                "title": {"type": "string"},
                "overview": {"type": "string"},
                "scope": {"type": "string"},
                "requirements": {"type": "string"},
                "timeline": {"type": "string"},
                "assumptions": {"type": "string"},
                "pending_information": {"type": "string"},
            },
        },
        "checklist": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label"],
                "properties": {"label": {"type": "string"}},
            },
        },
    },
}


def _build_prompt(message: str, repair: bool = False) -> str:
    """Create a conservative extraction prompt grounded in the source text."""
    repair_note = (
        "Your previous response did not satisfy the required JSON contract. "
        "Return only a complete object matching the configured response schema.\n\n"
        if repair
        else ""
    )
    return f"""You are BriefReady's requirements analyst. Return exactly one valid JSON object.

{repair_note}Convert the client's original request into the configured structured JSON response.

Rules:
- Extract only information explicitly stated in the source. Never invent requirements,
  assumptions, deadlines, budgets, users, platforms, integrations, or success metrics.
- CONFIRMED is for functional/project-scope requirements only: requested capabilities,
  user actions, pages, workflows, content, platforms, integrations, or design direction
  that the client explicitly states. Every item must copy one exact source phrase
  verbatim in source_phrase and have status "Verified".
- A field being mentioned is not the same as its value being provided. Treat values
  described as "undecided", "unknown", "not finalized", "not specified", "TBD",
  "pending", or "to be determined" as not provided. Never put those values in
  CONFIRMED, even when the field name appears in the source.
- Keep project metadata out of CONFIRMED. Timeline, budget, audience, ownership,
  launch date, success metrics, and other planning constraints belong in the brief's
  metadata fields and/or MISSING, not as functional requirements.
- UNCLEAR is only for a vague or ambiguous phrase that actually appears in the source.
  Copy that exact phrase, explain the ambiguity, and state what clarification is needed.
- MISSING is only for information absent from the source, or whose mentioned value
  is undecided, unknown, not finalized, or otherwise pending. This includes a field
  mentioned with an undecided, unknown, not-finalized, or otherwise pending value.
  Use status exactly "To be confirmed". A concrete value stated in the source is
  not missing; for example, a stated budget is not a missing budget.
- If exact features are said to be undecided, unknown, or not finalized, put the
  exact source phrase in UNCLEAR (not CONFIRMED); explain that the feature scope
  needs clarification. Budget and payment gateway with undecided/not-finalized
  values belong in MISSING.
- Ask relevant, practical clarification questions that resolve UNCLEAR or MISSING
  items. Do not duplicate questions or ask for facts already stated in the source.
- Populate every BRIEF field. Use only extracted information: title and overview are
  concise source-grounded summaries; scope and requirements contain functional scope;
  timeline contains only stated date/duration/timing language, never budget or other
  metadata, or "To be confirmed"; assumptions is "Not stated" unless explicitly
  supplied; pending_information lists only the missing fields.
- CHECKLIST contains only actionable deliverables directly grounded in confirmed
  functional scope. Do not add speculative work, metadata, or clarification questions.
- The response must contain exactly these six top-level keys: confirmed, unclear, missing,
  questions, brief, checklist. All six keys are required even when an array is empty.
- Use JSON syntax only: double-quoted keys and strings, no trailing commas, no comments.
- Do not wrap the JSON in Markdown code fences and do not add text before or after it.
- Every object must contain exactly the fields specified by the response schema; never add
  fields such as "confidence", "reason", or "source".
- For a short or incomplete request, keep unsupported arrays empty, put absent facts in
  missing, and still populate every brief string with grounded text or "Not stated"/
  "To be confirmed" as appropriate. Never fill gaps with guesses.

Required JSON shape (illustrative values, not facts to copy):
{{"confirmed":[{{"title":"...","source_phrase":"exact source words","status":"Verified"}}],
"unclear":[{{"phrase":"exact source words","explanation":"...","clarification_required":"..."}}],
"missing":[{{"field":"...","status":"To be confirmed","importance":"High"}}],
"questions":[{{"question":"...","priority":"High"}}],
"brief":{{"title":"...","overview":"...","scope":"...","requirements":"...",
"timeline":"...","assumptions":"...","pending_information":"..."}},
"checklist":[{{"label":"..."}}]}}

Client's original request:
---
{message}
---
"""


def _extract_json_object(raw_text: str) -> Any:
    """Decode the first complete JSON value, tolerating fences and surrounding prose."""
    text = raw_text.strip().lstrip("\ufeff")
    if not text:
        raise ValueError("response text is empty")

    # Prefer a fenced block when present, but do not require a fence. The decoder's
    # raw_decode handles trailing prose without accepting malformed JSON as valid.
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    candidates = [fenced.group(1)] if fenced else []
    candidates.append(text)
    decoder = json.JSONDecoder()
    last_error: json.JSONDecodeError | None = None
    for candidate in candidates:
        # The contract requires an object, so only consider object starts. This
        # avoids accepting an unrelated JSON array from surrounding prose.
        for match in re.finditer(r"\{", candidate):
            try:
                value, _end = decoder.raw_decode(candidate[match.start():])
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError as exc:
                last_error = exc
    if last_error is not None:
        raise ValueError("response did not contain a complete JSON value") from last_error
    raise ValueError("response did not contain a JSON object")


def _response_text(response: Any) -> str | None:
    """Read response text across current Gemini SDK response representations."""
    raw_text = getattr(response, "text", None)
    if isinstance(raw_text, str) and raw_text.strip():
        return raw_text
    candidates = getattr(response, "candidates", None) or []
    parts: list[str] = []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        for part in getattr(content, "parts", None) or []:
            part_text = getattr(part, "text", None)
            if isinstance(part_text, str):
                parts.append(part_text)
    return "".join(parts) or None


def _parse_response(response: Any) -> dict[str, Any]:
    """Read Gemini's parsed object or safely recover an object from response text."""
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, dict):
        return parsed
    if parsed is not None:
        parsed = _extract_json_object(parsed) if isinstance(parsed, str) else parsed
    else:
        raw_text = _response_text(response)
        if not raw_text:
            raise ValueError("response contained no text or parsed object")
        parsed = _extract_json_object(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError("decoded response was not a JSON object")
    return parsed


def _is_retryable_provider_error(error: Exception) -> bool:
    """Identify transient provider failures without exposing provider details."""
    message = str(error).lower()
    return any(marker in message for marker in ("429", "500", "502", "503", "504", "unavailable", "temporarily"))


def analyze_message(message: str) -> dict[str, Any]:
    """Analyze a request with Gemini, retrying malformed output once."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        logger.error("Gemini analysis unavailable: api_key_present=False")
        raise AIServiceNotConfiguredError("Gemini API is not configured.")

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        logger.error("Gemini analysis unavailable: sdk_imported=False")
        raise AIServiceNotConfiguredError("Gemini dependency is not installed.") from exc

    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)
    client = None
    try:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS))
        last_error: Exception | None = None
        provider_attempt = 0
        output_attempt = 0
        while True:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=_build_prompt(message, repair=output_attempt > 0),
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=OUTPUT_SCHEMA,
                        temperature=0.1,
                        max_output_tokens=3_000,
                    ),
                )
                return validate_analysis_response(message, _parse_response(response))
            except (json.JSONDecodeError, AnalysisValidationError, ValueError) as exc:
                last_error = exc
                validation_step = "schema_or_source_validation" if isinstance(exc, AnalysisValidationError) else "json_extraction"
                logger.warning(
                    "Gemini response rejected: validation_step=%s error_type=%s detail=%s",
                    validation_step,
                    type(exc).__name__,
                    " ".join(str(exc).split())[:240],
                )
                if output_attempt >= MAX_OUTPUT_RETRIES:
                    break
                output_attempt += 1
            except Exception as exc:
                if provider_attempt >= MAX_PROVIDER_RETRIES or not _is_retryable_provider_error(exc):
                    logger.error("Gemini provider call failed: error_type=%s retryable=False", type(exc).__name__)
                    raise
                provider_attempt += 1
                logger.warning(
                    "Transient Gemini provider failure: error_type=%s retrying_once=True",
                    type(exc).__name__,
                )
                time.sleep(0.5)
        reason = str(last_error) if last_error else "no response"
        logger.error("Gemini output validation failed after retry: reason=%s", reason)
        raise AIServiceMalformedResponseError(reason) from last_error
    except TimeoutError as exc:
        raise AIServiceTimeoutError("Gemini request timed out.") from exc
    except AIServiceError:
        raise
    except Exception as exc:  # Provider-specific exceptions vary by SDK version.
        if "timeout" in str(exc).lower():
            raise AIServiceTimeoutError("Gemini request timed out.") from exc
        raise AIServiceError("Gemini request failed.") from exc
    finally:
        if client is not None and hasattr(client, "close"):
            client.close()

# BriefReady AI Integration

## Structured extraction contract

`backend/ai_service.py` uses the official Google Gen AI Python SDK. It reads `GEMINI_API_KEY` from the process environment and never sends credentials to the browser. The default model is `gemini-3.5-flash-lite`; set `GEMINI_MODEL` to override it for a supported model available to your project.

Gemini is asked for a JSON response with six top-level fields:

- `confirmed`: explicit requirements linked to exact source phrases.
- `unclear`: vague phrases with an explanation and a required clarification.
- `missing`: absent information with `status: "To be confirmed"`.
- `questions`: deduplicated client questions with `High`, `Medium`, or `Low` priority.
- `brief`: title, overview, scope, requirements, timeline, assumptions, and pending information.
- `checklist`: grounded, actionable deliverables.

The SDK receives a JSON response schema, and `backend/validator.py` independently validates the returned object against the original client message. Confirmed source phrases must occur in that message after whitespace/case normalization; unsupported claims are rejected, never silently promoted or reclassified. If the model output is malformed, BriefReady makes one repair attempt. Provider errors, timeouts, missing credentials, and invalid final output are surfaced as safe API errors.

## Model limitations

Structured output improves consistency but does not prove factual correctness. The model can miss context, misunderstand a phrase, or classify an implicit requirement incorrectly. BriefReady therefore preserves source phrases, marks absent facts as pending, and presents the result as an editable starting point—not a perfect or authoritative project specification. Users should review the brief before sharing or committing to scope, budget, or timeline.

## Offline examples

The four request fixtures in `tests/example_requests.json` cover e-commerce, mobile application, website redesign, and vague business requests. They are examples for development and testing; they are not sent to Gemini automatically.

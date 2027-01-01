"""BriefReady Flask API entrypoint."""

from __future__ import annotations

import logging
import os
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

from backend.ai_service import (
    AIServiceError,
    AIServiceMalformedResponseError,
    AIServiceNotConfiguredError,
    AIServiceTimeoutError,
    analyze_message,
)
from backend.validator import validate_analyze_payload


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = PROJECT_ROOT / "public"

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger(__name__)
logger.info(
    "BriefReady Flask startup: module=%s python=%s cwd=%s gemini_key_present=%s",
    __file__,
    sys.executable,
    Path.cwd(),
    bool(os.getenv("GEMINI_API_KEY")),
)

app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
app.config["SHOW_DEVELOPMENT_ERRORS"] = os.getenv("BRIEFREADY_SHOW_DEVELOPMENT_ERRORS", "0") == "1"

ANALYZE_RATE_LIMIT = 20
ANALYZE_RATE_WINDOW_SECONDS = 60
_request_log: dict[str, deque[float]] = defaultdict(deque)
_request_log_lock = Lock()
ALLOWED_LOCAL_FRONTEND_ORIGINS = {
    "http://localhost:5500",
    "http://127.0.0.1:5500",
}


@app.before_request
def log_api_request_context():
    """Log safe process identity diagnostics for API requests only."""
    if request.path.startswith("/api/"):
        logger.info(
            "API request context: method=%s path=%s python=%s gemini_key_present=%s",
            request.method,
            request.path,
            sys.executable,
            bool(os.getenv("GEMINI_API_KEY")),
        )


def success_response(message: str, data: Any = None, status: int = 200):
    """Return the consistent success envelope used by the API."""
    body: dict[str, Any] = {"success": True, "message": message}
    if data is not None:
        body["data"] = data
    return jsonify(body), status


def error_response(message: str, status: int):
    """Return the consistent error envelope used by the API."""
    return jsonify({"success": False, "message": message}), status


def _rate_limit_key() -> str:
    """Return a low-sensitivity bucket key without logging client data."""
    return request.remote_addr or "unknown"


def _is_rate_limited() -> bool:
    """Apply a small per-instance abuse guard to the expensive AI endpoint."""
    now = time.monotonic()
    cutoff = now - ANALYZE_RATE_WINDOW_SECONDS
    key = _rate_limit_key()
    with _request_log_lock:
        if len(_request_log) > 10_000:
            stale_keys = [
                stored_key
                for stored_key, stored_timestamps in _request_log.items()
                if not stored_timestamps or stored_timestamps[-1] <= cutoff
            ]
            for stale_key in stale_keys:
                _request_log.pop(stale_key, None)
        timestamps = _request_log[key]
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if len(timestamps) >= ANALYZE_RATE_LIMIT:
            return True
        timestamps.append(now)
    return False


@app.after_request
def apply_security_headers(response):
    """Set conservative browser and API security headers."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        "script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
        "connect-src 'self' http://127.0.0.1:5000 http://localhost:5000; form-action 'self'",
    )
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        origin = request.headers.get("Origin")
        if origin in ALLOWED_LOCAL_FRONTEND_ORIGINS:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
            response.headers.add("Vary", "Origin")
    if request.is_secure or request.headers.get("X-Forwarded-Proto") == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.get("/")
def index():
    """Serve the generated frontend shell in local and Vercel deployments."""
    return send_from_directory(PUBLIC_DIR, "index.html")


@app.get("/api/health")
def health():
    """Return a lightweight service health response."""
    return success_response("BriefReady API is running")


@app.post("/api/analyze")
def analyze():
    """Validate and analyze one client project request."""
    if _is_rate_limited():
        response = error_response("Too many analysis requests. Please try again shortly.", 429)
        response[0].headers["Retry-After"] = str(ANALYZE_RATE_WINDOW_SECONDS)
        return response

    if not request.is_json:
        return error_response("Content-Type must be application/json.", 415)

    payload = request.get_json(silent=True)
    validation = validate_analyze_payload(payload)
    if not validation.is_valid:
        return error_response(validation.error or "Invalid request.", 400)

    try:
        analysis = analyze_message(validation.message or "")
    except AIServiceNotConfiguredError as exc:
        logger.error("AI service not configured in request process: reason=%s", str(exc))
        return error_response("AI analysis is not configured.", 503)
    except AIServiceTimeoutError:
        return error_response("AI analysis timed out. Please try again.", 504)
    except AIServiceMalformedResponseError as exc:
        logger.error("AI output contract rejected: reason=%s", exc.reason)
        message = f"AI analysis validation failed: {exc.reason}"
        return error_response(message, 502)
    except AIServiceError as exc:
        logger.error(
            "AI provider failure during analysis: error_type=%s",
            type(exc).__name__,
        )
        message = "AI analysis is temporarily unavailable."
        if app.config["SHOW_DEVELOPMENT_ERRORS"]:
            message = f"{message} {exc}"
        return error_response(message, 502)
    except Exception as exc:
        logger.error("Unexpected analysis failure: %s", type(exc).__name__)
        return error_response("An unexpected server error occurred.", 500)

    return success_response("Request analyzed successfully.", analysis)


@app.errorhandler(413)
def request_too_large(_error):
    """Handle bodies larger than Flask's configured request limit."""
    return error_response("Request body is too large.", 413)


if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )

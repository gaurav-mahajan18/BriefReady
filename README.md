# BriefReady

BriefReady turns unclear client project requests into structured, reviewable project briefs. It extracts explicit requirements, identifies ambiguity and missing information, proposes clarification questions, and creates a practical deliverables checklist.

The project is intentionally built as a small single-repository Flask application with a framework-free frontend. It does not use React, a Node.js backend, a database, or client-side AI credentials.

## Problem statement

Client requests often arrive as incomplete emails, meeting notes, or loosely defined ideas. Teams lose time translating those requests into scope, requirements, decisions, and next steps. BriefReady creates a grounded first draft while keeping uncertainty visible for human review.

## Features

- Responsive HTML/CSS/Vanilla JavaScript interface.
- Client request capture with validation, character limits, privacy guidance, loading state, retry, and error handling.
- Gemini-powered structured extraction through the server-side Google Gen AI SDK.
- Confirmed requirements linked to exact source phrases.
- Unclear requirements with explanations and clarification needs.
- Missing information marked `To be confirmed`.
- Prioritized clarification questions.
- Editable project brief and interactive deliverables checklist.
- Server-side response verification against the original client message.
- Safe HTML rendering, security headers, request limits, and basic abuse protection.

## Tech stack

- Frontend: HTML5, CSS3, Vanilla JavaScript.
- Backend: Python 3.12+, Flask 3.
- AI: official `google-genai` Python SDK and Gemini API.
- Validation: Python verification engine in `backend/validator.py`.
- Deployment: Vercel Python runtime.
- Source control: one GitHub repository.

## Architecture

```text
Browser
  │  same-origin POST /api/analyze
  ▼
Flask application: backend/app.py
  ├── validator.py      request and AI response verification
  └── ai_service.py     Gemini SDK boundary
          │
          ▼
      Gemini API
```

Frontend source remains in `frontend/`. The build script copies it to `public/`, which Flask serves as the production static surface. The browser never receives `GEMINI_API_KEY`; only the Flask backend reads it from the process environment.

## Folder structure

```text
BriefReady/
├── backend/
│   ├── app.py
│   ├── ai_service.py
│   ├── validator.py
│   └── __init__.py
├── frontend/
│   ├── index.html
│   ├── style.css
│   ├── script.js
│   └── assets/
├── public/                 # generated production frontend
├── scripts/
│   └── build_frontend.py
├── tests/
│   ├── example_requests.json
│   ├── test_ai_service.py
│   ├── test_security.py
│   └── test_validator.py
├── docs/
├── requirements.txt
├── pyproject.toml
├── vercel.json
└── .gitignore
```

## Local setup

PowerShell:

```powershell
cd D:\PromptX\BriefReady
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/build_frontend.py
```

Set the Gemini key only in the local process environment or a Vercel Environment Variable:

```powershell
$env:GEMINI_API_KEY = "your-real-key"
$env:GEMINI_MODEL = "gemini-3.5-flash-lite"
```

Never place a real key in source files. `.env`, `.env.*`, virtual environments, caches, logs, temporary files, and build artifacts are ignored by Git. Do not commit real credentials.

## Run commands

Start Flask locally:

```powershell
python -m flask --app backend.app run --debug
```

The application is available at `http://127.0.0.1:5000`.

Run the test suite:

```powershell
python -m unittest discover -s tests -v
```

Rebuild production frontend files:

```powershell
python scripts/build_frontend.py
```

## API documentation

### `GET /api/health`

Returns:

```json
{
  "success": true,
  "message": "BriefReady API is running"
}
```

### `POST /api/analyze`

Request:

```json
{
  "message": "We need a premium website for our coffee shop before the summer menu."
}
```

Successful responses return `success: true` and a structured `data` object containing `confirmed`, `unclear`, `missing`, `questions`, `brief`, and `checklist`.

Possible error statuses include:

- `400`: invalid, empty, or oversized message.
- `415`: request is not JSON.
- `429`: analysis rate limit reached.
- `502`: Gemini provider failure or malformed final output.
- `503`: Gemini is not configured.
- `504`: Gemini request timeout.

## Deployment guide: Vercel

Vercel loads the Flask WSGI app using the custom entrypoint in `pyproject.toml`:

```toml
[tool.vercel]
entrypoint = "backend.app:app"
```

The same file runs the frontend build:

```toml
[tool.vercel.scripts]
build = "python scripts/build_frontend.py"
```

`vercel.json` contains only the Python function runtime mapping and does not use legacy `builds` configuration. Before deployment:

1. Import this repository into Vercel.
2. Set `GEMINI_API_KEY` in Vercel Project Settings → Environment Variables.
3. Optionally set `GEMINI_MODEL` to a supported Gemini model.
4. Deploy from the repository root.
5. Verify `/`, `/style.css`, `/script.js`, `/api/health`, and `/api/analyze`.

The frontend uses same-origin `/api/analyze` in production. For a separately served local frontend, define `window.BRIEFREADY_API_URL` before `script.js` loads; this is a URL only and must never contain credentials.

## Security and limitations

The AI output is a grounded draft, not a guaranteed specification. The validator rejects confirmed claims whose source phrase is absent from the original request, but users must still review scope, budget, timeline, and assumptions before committing. Gemini receives the submitted request by design, so do not submit passwords, payment details, or confidential client information.

See the supporting documents in `docs/`, especially `AI_INTEGRATION.md`, `SECURITY_AUDIT.md`, `ARCHITECTURE.md`, and `TESTING_REPORT.md`.

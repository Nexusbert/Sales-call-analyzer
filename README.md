# Sales Call Analyzer

Sales Call Analyzer is an AI-powered backend platform that turns sales conversations into structured, actionable intelligence. It helps revenue teams capture call recordings, transcribe them, identify speakers, score performance against a sales rubric, detect objections, and generate CRM-ready summaries without manual effort.

## Why it exists

Modern sales teams need more than raw call recordings. They need insight that is searchable, consistent, and immediately useful for coaching, forecasting, and follow-up. This platform automates that workflow so teams can focus on conversations instead of administrative review.

## Core capabilities

- Upload call recordings directly from a local file
- Accept recordings from a public or signed remote URL
- Automatically transcribe audio using advanced speech recognition
- Separate speakers for clearer conversation context
- Score calls against customizable sales rubrics
- Detect objections and summarize key moments
- Generate structured CRM summaries, next steps, and deal risk insights
- Expose a robust API for integrations with downstream tools

## Technology stack

- FastAPI for the API layer
- SQLAlchemy with async PostgreSQL support
- Cloudinary for media storage
- faster-whisper for transcription
- pyannote.audio for speaker diarization
- Gemini for rubric-based scoring and structured insights
- Privy for authentication and token verification

## How the pipeline works

Once a recording is submitted, the system processes it through the following stages:

1. Upload and storage
2. Transcription and speaker diarization
3. Scoring against the selected rubric
4. Objection detection and insight generation
5. Structured result storage for retrieval and review

The workflow is designed so transcription and scoring can be handled independently, allowing retries or updates without reprocessing the full call unnecessarily.

## Getting started

### Prerequisites

- Python 3.10+
- PostgreSQL
- Cloudinary account
- Privy app credentials
- Gemini API key
- HuggingFace token for pyannote

### Installation

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Environment configuration

Create a local environment file with the required credentials:

```bash
cp .env.example .env
```

Then configure the following values:

- DATABASE_URL
- CLOUDINARY credentials
- PRIVY app ID, secret, and JWKS URL
- GEMINI_API_KEY
- HUGGINGFACE_TOKEN

### Run locally

```bash
uvicorn app.main:app --reload
```

## API overview

### Calls

- POST /calls/upload — upload a file for processing
- POST /calls/upload-url — process a call from a direct audio/video URL
- GET /calls/{call_id} — retrieve full call details and analysis
- POST /calls/{call_id}/rescore — re-run scoring for an existing call
- GET /calls — list calls for the authenticated user

Remote URL ingestion is supported through the URL endpoint. The supplied URL should point directly to the recording file itself and be publicly accessible or signed for access.

Example request:

```json
{
  "recording_url": "https://example.com/recording.mp3",
  "title": "Q2 Pipeline Review",
  "rep_name": "Ava",
  "prospect_name": "Jordan"
}
```

### Rubrics

- GET /rubrics — list available rubrics
- POST /rubrics — create or customize a rubric
- GET /rubrics/{id} — fetch a specific rubric

### Health

- GET /health — service health check

## What the analysis includes

Each scored call can produce:

- Speaker role mapping
- Rubric-based scoring with rationale
- Objection detection and handling quality
- Talk-time ratio
- CRM-ready summary
- Pain points and next steps
- Deal risk assessment

## Project status

This backend is designed as a production-ready foundation for call intelligence workflows, with room for further expansion into richer front-end experiences, workflow automation, and deeper analytics.


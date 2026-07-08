"""
Scoring pipeline (Gemini 3.5 Flash):

1. Rubric scoring — score the transcript against a configurable rubric
   (sections + weights), each section gets a score + reasoning + a
   timestamp reference back to the transcript.
2. Objection detection — find objections raised, classify type, judge
   whether they were handled well, with reasoning + timestamp.
3. CRM summary — short summary, pain points, objection recap, next steps,
   deal risk rating, formatted for paste into HubSpot/Salesforce.

All three are single-call structured JSON generations against Gemini,
using response_mime_type="application/json" + a response_schema so we get
back parseable JSON instead of having to regex-strip markdown fences.
"""
import json

from google import genai
from google.genai import types

from app.config import settings

_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


DEFAULT_RUBRIC_SECTIONS = [
    {
        "key": "opening",
        "label": "Opening",
        "weight": 10,
        "criteria": [
            "Rep introduces themselves and the purpose of the call clearly",
            "Rep sets an agenda or confirms time available",
            "Rep builds rapport without wasting time",
        ],
    },
    {
        "key": "discovery",
        "label": "Discovery Questions",
        "weight": 25,
        "criteria": [
            "Rep asks open-ended questions about needs/pain points",
            "Rep digs past surface-level answers (follow-up questions)",
            "Rep uncovers budget, timeline, or decision process",
        ],
    },
    {
        "key": "objection_handling",
        "label": "Objection Handling",
        "weight": 25,
        "criteria": [
            "Rep acknowledges objections rather than dismissing them",
            "Rep reframes or addresses the underlying concern",
            "Rep doesn't get defensive or talk over the prospect",
        ],
    },
    {
        "key": "value_articulation",
        "label": "Value Articulation",
        "weight": 20,
        "criteria": [
            "Rep ties product/service value to the prospect's stated needs",
            "Rep uses concrete examples, numbers, or proof points",
            "Rep avoids generic feature-dumping",
        ],
    },
    {
        "key": "closing",
        "label": "Closing",
        "weight": 20,
        "criteria": [
            "Rep proposes a clear, specific next step",
            "Rep confirms mutual commitment (date/time/owner)",
            "Rep summarizes the call before ending",
        ],
    },
]


def _format_transcript_for_prompt(segments: list[dict]) -> str:
    lines = []
    for seg in segments:
        lines.append(f"[{seg['start']:.1f}s | {seg['speaker']}] {seg['text']}")
    return "\n".join(lines)


SCORING_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "speaker_roles": {
            "type": "object",
            "description": "Map each diarized speaker label to 'rep' or 'prospect'",
            "additionalProperties": {"type": "string", "enum": ["rep", "prospect", "unknown"]},
        },
        "overall_score": {"type": "number"},
        "section_scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "score": {"type": "number"},
                    "max": {"type": "number"},
                    "reasoning": {"type": "string"},
                    "timestamp": {"type": "number"},
                },
                "required": ["key", "score", "max", "reasoning"],
            },
        },
        "objections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["price", "timing", "authority", "trust", "competitor", "other"],
                    },
                    "timestamp": {"type": "number"},
                    "prospect_quote_paraphrase": {"type": "string"},
                    "handled_well": {"type": "boolean"},
                    "handling_notes": {"type": "string"},
                },
                "required": ["type", "timestamp", "handled_well", "handling_notes"],
            },
        },
        "talk_time_ratio": {
            "type": "object",
            "properties": {
                "rep": {"type": "number"},
                "prospect": {"type": "number"},
            },
        },
        "crm_summary": {"type": "string"},
        "deal_risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "next_steps": {
            "type": "array",
            "items": {"type": "string"},
        },
        "pain_points": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": [
        "speaker_roles", "overall_score", "section_scores", "objections",
        "talk_time_ratio", "crm_summary", "deal_risk", "next_steps", "pain_points",
    ],
}


def _build_prompt(transcript_text: str, rubric_sections: list[dict]) -> str:
    rubric_json = json.dumps(rubric_sections, indent=2)
    return f"""You are an expert sales coach analyzing a sales call transcript.

The transcript below has diarized speaker labels (e.g. SPEAKER_00, SPEAKER_01)
that are NOT yet mapped to roles. First, determine which speaker is the sales
rep and which is the prospect based on conversation content (the rep asks
discovery questions, pitches, handles objections; the prospect describes their
situation, raises concerns, asks about pricing/timeline).

Then score the call against this rubric. Each section has a weight (out of 100
total) — score each section on its own scale (e.g. out of 10) and also
contribute to overall_score, which should be a 0-100 weighted composite.

RUBRIC:
{rubric_json}

For every section score, ground your reasoning in specific moments from the
transcript and cite an approximate timestamp (seconds) where relevant.

Also:
- Detect every objection the prospect raises (price, timing, authority, trust,
  competitor, or other). For each, judge whether the rep handled it well and
  explain why or why not, citing the timestamp.
- Estimate talk_time_ratio as the proportion of total speaking time for rep
  vs prospect (should sum to ~1.0).
- Write a crm_summary: 3-5 sentences, professional, suitable to paste directly
  into a CRM. Cover what was discussed, prospect's situation, and outcome.
- List concrete pain_points the prospect mentioned.
- List next_steps as specific, actionable items (not vague).
- Assign deal_risk (low/medium/high) based on unresolved objections, prospect
  engagement level, and clarity of next steps.

TRANSCRIPT:
{transcript_text}

Respond with JSON matching the provided schema only. No markdown, no preamble.
"""


async def score_call(segments: list[dict], rubric_sections: list[dict] | None = None) -> dict:
    """
    Runs the full scoring pass against Gemini 3.5 Flash and returns a dict
    matching CallScore's fields, plus speaker_roles and pain_points for the
    caller to persist/merge as needed.
    """
    rubric_sections = rubric_sections or DEFAULT_RUBRIC_SECTIONS
    transcript_text = _format_transcript_for_prompt(segments)
    prompt = _build_prompt(transcript_text, rubric_sections)

    client = _get_client()

    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SCORING_RESPONSE_SCHEMA,
            temperature=0.2,
        ),
    )

    result = json.loads(response.text)
    return result

"""
Transcription pipeline:
1. faster-whisper transcribes audio -> word-level timestamped segments
2. pyannote.audio diarizes the same audio -> speaker turns
3. We merge the two: each Whisper segment gets tagged with the speaker
   whose diarization turn overlaps it the most.

Requires:
- A HuggingFace token with access to pyannote/speaker-diarization-3.1
  (accept the model's user agreement on HF first)
- GPU strongly recommended for large-v3 in real time; CPU works but is slow.
"""
import tempfile
import os
from dataclasses import dataclass

import httpx
from faster_whisper import WhisperModel
from pyannote.audio import Pipeline

from app.config import settings

_whisper_model: WhisperModel | None = None
_diarization_pipeline: Pipeline | None = None


def _get_whisper_model() -> WhisperModel:
    global _whisper_model
    if _whisper_model is None:
        _whisper_model = WhisperModel(
            settings.whisper_model_size,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
        )
    return _whisper_model


def _get_diarization_pipeline() -> Pipeline:
    global _diarization_pipeline
    if _diarization_pipeline is None:
        _diarization_pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            use_auth_token=settings.huggingface_token,
        )
        if settings.whisper_device == "cuda":
            import torch
            _diarization_pipeline.to(torch.device("cuda"))
    return _diarization_pipeline


@dataclass
class SpeakerTurn:
    start: float
    end: float
    speaker: str


async def _download_to_temp(url: str, suffix: str = ".mp3") -> str:
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, follow_redirects=True, timeout=120.0)
        resp.raise_for_status()

    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as f:
        f.write(resp.content)
    return path


def _run_whisper(audio_path: str) -> list[dict]:
    model = _get_whisper_model()
    segments, _info = model.transcribe(audio_path, word_timestamps=False, vad_filter=True)
    return [
        {"start": seg.start, "end": seg.end, "text": seg.text.strip()}
        for seg in segments
    ]


def _run_diarization(audio_path: str) -> list[SpeakerTurn]:
    pipeline = _get_diarization_pipeline()
    diarization = pipeline(audio_path)
    turns = []
    for turn, _, speaker in diarization.itertracks(yield_label=True):
        turns.append(SpeakerTurn(start=turn.start, end=turn.end, speaker=speaker))
    return turns


def _assign_speaker(seg_start: float, seg_end: float, turns: list[SpeakerTurn]) -> str:
    """Pick the diarization turn with the greatest overlap with this Whisper segment."""
    best_speaker = "UNKNOWN"
    best_overlap = 0.0
    for turn in turns:
        overlap = min(seg_end, turn.end) - max(seg_start, turn.start)
        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = turn.speaker
    return best_speaker


async def transcribe_call(cloudinary_url: str) -> dict:
    """
    Downloads the audio from Cloudinary, runs Whisper + diarization,
    returns merged speaker-labeled segments and full text.
    """
    audio_path = await _download_to_temp(cloudinary_url)

    try:
        whisper_segments = _run_whisper(audio_path)
        speaker_turns = _run_diarization(audio_path)

        merged = []
        for seg in whisper_segments:
            speaker = _assign_speaker(seg["start"], seg["end"], speaker_turns)
            merged.append({
                "speaker": speaker,
                "start": round(seg["start"], 2),
                "end": round(seg["end"], 2),
                "text": seg["text"],
            })

        full_text = "\n".join(f"[{s['speaker']}] {s['text']}" for s in merged)

        return {"segments": merged, "full_text": full_text}
    finally:
        os.remove(audio_path)

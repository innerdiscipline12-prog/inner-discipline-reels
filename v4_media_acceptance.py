"""Independent media acceptance checks for local V33 experiment artifacts.

This module does not import or modify V33 creative-generation logic. It measures
the rendered media, transcribes the rendered audio with Whisper, compares the
transcript to the recorded script, and writes an auditable acceptance report.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path

AV_SYNC_TOLERANCE_SECONDS = 0.10
TTS_AUDIO_TOLERANCE_SECONDS = 0.20
LINE_MATCH_THRESHOLD = 0.70
HOOK_CTA_MATCH_THRESHOLD = 0.78
OVERALL_MATCH_THRESHOLD = 0.82


def _probe_media(mp4_path: Path) -> dict:
    command = [
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,duration",
        "-of", "json", str(mp4_path),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    payload = json.loads(result.stdout)
    streams = payload.get("streams") or []
    format_duration = float((payload.get("format") or {}).get("duration") or 0)
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not video or not audio:
        raise RuntimeError("Rendered MP4 must contain both video and audio streams.")
    video_duration = float(video[0].get("duration") or format_duration)
    audio_duration = float(audio[0].get("duration") or format_duration)
    values = (format_duration, video_duration, audio_duration)
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise RuntimeError(f"Invalid media durations reported by ffprobe: {values}")
    return {
        "container_duration_seconds": round(format_duration, 3),
        "video_duration_seconds": round(video_duration, 3),
        "audio_duration_seconds": round(audio_duration, 3),
        "audio_video_delta_seconds": round(abs(video_duration - audio_duration), 3),
    }


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text or "").lower())


def _ordered_token_coverage(expected: str, actual: str) -> float:
    """Fraction of expected words found in order in the recognized transcript."""
    expected_tokens = _tokens(expected)
    actual_tokens = _tokens(actual)
    if not expected_tokens:
        return 0.0
    matcher = SequenceMatcher(a=expected_tokens, b=actual_tokens, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return matched / len(expected_tokens)


def transcribe_audio(mp4_path: Path, model_size: str = "tiny.en") -> dict:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Audio transcription unavailable: faster-whisper is not installed. "
            "Acceptance must remain blocked."
        ) from exc

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(mp4_path), beam_size=5, vad_filter=True, condition_on_previous_text=False
    )
    transcript_segments = []
    for segment in segments:
        text = str(segment.text or "").strip()
        if text:
            transcript_segments.append({
                "start": round(float(segment.start), 3),
                "end": round(float(segment.end), 3),
                "text": text,
            })
    transcript = " ".join(item["text"] for item in transcript_segments).strip()
    if not transcript:
        raise RuntimeError("Whisper returned an empty transcript; acceptance blocked.")
    return {
        "engine": "faster-whisper",
        "model": model_size,
        "language": getattr(info, "language", None),
        "language_probability": round(float(getattr(info, "language_probability", 0.0)), 4),
        "transcript": transcript,
        "segments": transcript_segments,
    }


def verify_media(retention_path: Path, model_size: str = "tiny.en",
                 transcriber=transcribe_audio) -> dict:
    metadata = json.loads(retention_path.read_text(encoding="utf-8"))
    provenance = metadata.get("actual_creative_provenance") or {}
    script_lines = provenance.get("script_lines") or []
    if not script_lines or not all(isinstance(line, str) and line.strip() for line in script_lines):
        raise RuntimeError("Retention JSON lacks verified script_lines; speech check cannot run.")
    if provenance.get("verified_from_actual_script") is not True:
        raise RuntimeError("Script provenance is not verified; speech check cannot run.")

    mp4_path = retention_path.with_name(retention_path.name[:-len("_retention.json")] + ".mp4")
    if not mp4_path.is_file() or mp4_path.stat().st_size <= 0:
        raise RuntimeError(f"Matching MP4 missing or empty: {mp4_path}")

    media = _probe_media(mp4_path)
    if media["audio_video_delta_seconds"] > AV_SYNC_TOLERANCE_SECONDS:
        raise RuntimeError(
            "Audio/video duration mismatch: "
            f"{media['audio_video_delta_seconds']:.3f}s exceeds "
            f"{AV_SYNC_TOLERANCE_SECONDS:.3f}s."
        )

    transcript_data = transcriber(mp4_path, model_size)
    transcript = transcript_data.get("transcript", "")
    if not transcript.strip():
        raise RuntimeError("Transcriber returned no recognized speech.")

    line_results = []
    for index, expected in enumerate(script_lines):
        coverage = _ordered_token_coverage(expected, transcript)
        threshold = HOOK_CTA_MATCH_THRESHOLD if index in (0, len(script_lines) - 1) else LINE_MATCH_THRESHOLD
        line_results.append({
            "line_number": index + 1,
            "role": "hook" if index == 0 else ("cta" if index == len(script_lines) - 1 else "supporting"),
            "expected": expected,
            "ordered_word_coverage": round(coverage, 4),
            "threshold": threshold,
            "passed": coverage >= threshold,
        })

    all_expected = " ".join(script_lines)
    overall = _ordered_token_coverage(all_expected, transcript)
    speech_passed = (
        overall >= OVERALL_MATCH_THRESHOLD
        and all(item["passed"] for item in line_results)
    )
    expected_tts = (metadata.get("experiment_execution") or {}).get(
        "quality_gate_evidence", {}
    ).get("actual_tts_duration_seconds")
    if expected_tts is None:
        raise RuntimeError(
            "Retention evidence lacks actual_tts_duration_seconds; "
            "duration consistency cannot be verified."
        )
    expected_tts = float(expected_tts)
    if not math.isfinite(expected_tts) or expected_tts <= 0:
        raise RuntimeError("actual_tts_duration_seconds must be a finite positive number.")
    tts_delta = round(abs(expected_tts - media["audio_duration_seconds"]), 3)
    tts_duration_passed = tts_delta <= TTS_AUDIO_TOLERANCE_SECONDS

    predicted = metadata.get("predicted_duration")
    predicted_delta = (
        round(abs(float(predicted) - media["video_duration_seconds"]), 3)
        if predicted is not None else None
    )
    report = {
        "schema_version": 1,
        "status": "passed" if speech_passed and tts_duration_passed else "failed",
        "audio_transcription_verified": speech_passed,
        "speech_overall_ordered_word_coverage": round(overall, 4),
        "speech_line_checks": line_results,
        "transcription": transcript_data,
        "media_durations": media,
        "duration_policy": {
            "audio_video_sync_tolerance_seconds": AV_SYNC_TOLERANCE_SECONDS,
            "tts_audio_tolerance_seconds": TTS_AUDIO_TOLERANCE_SECONDS,
            "predicted_duration_semantics": (
                "Pre-render smart-duration estimate; diagnostic only, not a measured stream duration."
            ),
            "predicted_duration_seconds": predicted,
            "predicted_vs_actual_video_delta_seconds": predicted_delta,
            "predicted_duration_is_not_used_as_a_hard_gate": True,
            "actual_tts_vs_audio_delta_seconds": tts_delta,
            "actual_tts_duration_check_passed": tts_duration_passed,
        },
    }
    metadata["media_acceptance"] = report
    retention_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    if report["status"] != "passed":
        raise RuntimeError(
            "Media acceptance failed. Inspect media_acceptance in the retention JSON; "
            "the artifact must not be accepted."
        )
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retention", required=True, type=Path)
    parser.add_argument("--model", default="tiny.en")
    args = parser.parse_args()
    result = verify_media(args.retention, model_size=args.model)
    print(json.dumps({
        "status": result["status"],
        "audio_transcription_verified": result["audio_transcription_verified"],
        "speech_overall_ordered_word_coverage": result["speech_overall_ordered_word_coverage"],
        "media_durations": result["media_durations"],
        "duration_policy": result["duration_policy"],
        "retention": str(args.retention),
    }, indent=2))


if __name__ == "__main__":
    main()

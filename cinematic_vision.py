"""INNER Discipline Cinematic Engine V2 — AI visual intelligence.

Samples real video frames, applies the V1 technical gate, and asks a vision model
to score scene/story alignment, action, emotional fit, composition and cinematic
quality. A candidate is never accepted when the vision review is unavailable or
when any hard quality threshold fails.
"""
import base64
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

import cv2
import numpy as np
from PIL import Image

from cinematic_engine import inspect_frames

VISION_MODEL = os.getenv("CINEMATIC_VISION_MODEL", "gemini-3.8-flash")
MAX_CANDIDATES = 5
MAX_CANDIDATES_PER_REQUEST = 2
FRAMES_PER_CANDIDATE = 4
MINIMUM_COMPOSITE_SCORE = 6.5
HARD_THRESHOLDS = {
    "message_relevance": 6.0,
    "action_match": 5.0,
    "emotional_fit": 6.0,
    "composition": 5.0,
    "cinematic_quality": 6.0,
    "brand_fit": 5.0,
}
SCORE_WEIGHTS = {
    "message_relevance": 0.25,
    "action_match": 0.20,
    "emotional_fit": 0.20,
    "composition": 0.15,
    "cinematic_quality": 0.15,
    "brand_fit": 0.05,
}
REQUEST_TIMEOUT_SECONDS = 90
MAX_API_ATTEMPTS = 4
RETRYABLE_HTTP_STATUSES = {429, 500, 502, 503, 504}
MAX_REQUEST_BYTES = 18 * 1024 * 1024


def sample_video_frames(video_path, frame_count=FRAMES_PER_CANDIDATE):
    """Sample evenly spaced RGB frames from a local video file."""
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        return []

    try:
        total_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if total_frames < 2:
            return []

        indexes = np.linspace(
            0, max(0, total_frames - 1), min(int(frame_count), total_frames)
        )
        sampled = []
        seen = set()
        for raw_index in indexes:
            index = int(round(float(raw_index)))
            if index in seen:
                continue
            seen.add(index)
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, bgr = capture.read()
            if not ok or bgr is None:
                continue
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            sampled.append({
                "time_seconds": round(index / fps, 2) if fps > 0 else 0.0,
                "image": rgb,
            })
        return sampled
    finally:
        capture.release()


def _encode_frame_data_url(frame):
    """Resize and JPEG-encode a sampled RGB frame for vision input."""
    image = Image.fromarray(np.asarray(frame).astype(np.uint8)).convert("RGB")
    image.thumbnail((640, 640), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=72, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/jpeg;base64," + encoded


def _script_context(script):
    lines = getattr(script, "lines", []) or []
    return {
        "title": str(getattr(script, "title", "") or ""),
        "cover": str(getattr(script, "cover", "") or ""),
        "category": str(getattr(script, "category", "") or ""),
        "mood": str(getattr(script, "mood", "") or ""),
        "task": str(getattr(script, "task", "") or ""),
        "narration": [str(line) for line in lines],
    }


def _response_schema():
    score = {"type": "number", "minimum": 0, "maximum": 10}
    return {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "candidate_id": {"type": "string"},
                        "scene_description": {"type": "string"},
                        "message_relevance": score,
                        "action_match": score,
                        "emotional_fit": score,
                        "composition": score,
                        "cinematic_quality": score,
                        "brand_fit": score,
                        "risk_flags": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "reason": {"type": "string"},
                    },
                    "required": [
                        "candidate_id", "scene_description", "message_relevance",
                        "action_match", "emotional_fit", "composition",
                        "cinematic_quality", "brand_fit", "risk_flags", "reason",
                    ],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["candidates"],
        "additionalProperties": False,
    }


def _build_payload(candidates, script, model=None):
    """Build a Gemini Interactions API request with sampled image frames."""
    context = _script_context(script)
    instructions = (
        "You are the visual editor for INNER Discipline, a premium, dark, "
        "cinematic men's discipline brand. Judge the actual visible footage, "
        "not the filename or the folder. The narration is the meaning the "
        "footage must support. A literal scene or a clear visual metaphor is "
        "acceptable, but generic footage that merely looks dark is not a match. "
        "Score every candidate independently from 0 to 10. "
        "message_relevance = how clearly the visible scene supports the message; "
        "action_match = whether the visible action reinforces what is being said; "
        "emotional_fit = whether the scene carries the intended emotional tone; "
        "composition = subject clarity, framing, depth, negative space for "
        "lower-centre captions and suitability for a 9:16 crop; "
        "cinematic_quality = intentional lighting, depth, movement, texture and "
        "visual coherence, not just a dark filter; "
        "brand_fit = realistic, restrained, purposeful INNER Discipline style. "
        "Penalize unrelated activity, weak or confusing subjects, distracting "
        "backgrounds, visible watermarks/text, poor framing, flat stock-looking "
        "shots and scenes that contradict the narration. Do not infer an action "
        "that is not visible in the sampled frames. Do not give high scores just "
        "because the subject is a man or the clip is dark. Return only the "
        "requested structured scores and concise evidence-based reasons."
    )
    parts = [{
        "type": "text",
        "text": (
            instructions + "\n\nREEL SCRIPT CONTEXT:\n" +
            json.dumps(context, ensure_ascii=False) +
            "\n\nEvaluate these candidates. Each image is labelled with its " 
            "candidate ID and sample timestamp. Judge the sequence of frames " 
            "as one short clip, not as unrelated still images."
        ),
    }]
    for candidate in candidates:
        for frame_number, frame in enumerate(candidate["frames"], start=1):
            parts.append({
                "type": "text",
                "text": "CANDIDATE {} — FRAME {} — {:.2f}s".format(
                    candidate["candidate_id"], frame_number, frame["time_seconds"]
                ),
            })
            data_url = _encode_frame_data_url(frame["image"])
            parts.append({
                "type": "image",
                "data": data_url.split(",", 1)[1],
                "mime_type": "image/jpeg",
            })

    return {
        "model": model or VISION_MODEL,
        "input": parts,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": _response_schema(),
        },
    }


def _call_gemini_interactions(payload, api_key):
    """Call Gemini's Interactions API without logging credentials or image data."""
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_REQUEST_BYTES:
        raise RuntimeError("Cinematic vision request exceeded the configured size limit.")

    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=body,
        headers={
            "x-goog-api-key": api_key,
            "Api-Revision": "2026-05-20",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    for attempt in range(MAX_API_ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            break
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read(1200).decode("utf-8", errors="replace")
            except Exception:
                detail = "provider returned no error details"
            detail = re.sub(r"[\x00-\x1f\x7f]", " ", detail)
            detail = " ".join(detail.split())[:300]
            if exc.code in RETRYABLE_HTTP_STATUSES and attempt < MAX_API_ATTEMPTS - 1:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = min(30.0, max(0.0, float(retry_after))) if retry_after else float(2 ** attempt)
                except (TypeError, ValueError):
                    delay = float(2 ** attempt)
                time.sleep(delay)
                continue
            raise RuntimeError(
                "Gemini vision API returned HTTP {} after {} attempt(s): {}".format(
                    exc.code, attempt + 1, detail
                )
            ) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < MAX_API_ATTEMPTS - 1:
                time.sleep(float(2 ** attempt))
                continue
            raise RuntimeError(
                "Gemini vision API request failed after {} attempt(s): {}".format(
                    attempt + 1, type(exc).__name__
                )
            ) from None

    if len(raw) > 4 * 1024 * 1024:
        raise RuntimeError("Gemini vision API response exceeded 4 MB.")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("Gemini vision API returned invalid JSON.") from None
    if result.get("status") not in (None, "completed"):
        raise RuntimeError(
            "Gemini vision interaction did not complete (status: {}).".format(
                result.get("status")
            )
        )
    return result


def _extract_structured_result(response):
    if isinstance(response, dict) and isinstance(response.get("candidates"), list):
        return response
    if isinstance(response, dict) and isinstance(response.get("output_text"), str):
        raw_text = response["output_text"]
    else:
        text_parts = []
        steps = response.get("steps", []) if isinstance(response, dict) else []
        for step in steps:
            if step.get("type") != "model_output":
                continue
            for part in step.get("content", []):
                if part.get("type") == "text":
                    text_parts.append(part.get("text", ""))
        raw_text = "\n".join(text_parts)
    if not raw_text:
        raise RuntimeError("Cinematic vision response contained no structured output.")
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw_text, flags=re.DOTALL)
        if not match:
            raise RuntimeError("Cinematic vision response was not valid JSON.") from None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            raise RuntimeError("Cinematic vision response was not valid JSON.") from None


def _score_review(review):
    scores = {}
    for key in SCORE_WEIGHTS:
        value = review.get(key)
        if isinstance(value, bool):
            raise ValueError("Vision score must be numeric.")
        number = float(value)
        if not 0.0 <= number <= 10.0:
            raise ValueError("Vision score must be between 0 and 10.")
        scores[key] = number
    composite = sum(scores[key] * weight for key, weight in SCORE_WEIGHTS.items())
    failed_gates = [
        key for key, threshold in HARD_THRESHOLDS.items()
        if scores[key] < threshold
    ]
    accepted = not failed_gates and composite >= MINIMUM_COMPOSITE_SCORE
    return scores, round(composite, 2), accepted, failed_gates


def rank_video_candidates(
    candidate_paths,
    script,
    api_key=None,
    request_fn=None,
    frame_sampler=None,
    max_candidates=MAX_CANDIDATES,
):
    """Inspect candidate clips and return the highest-scoring acceptable scene.

    Technical V1 checks run first. Vision/API failures raise rather than silently
    falling back to uninspected footage when this function is invoked.
    """
    key = (api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip()
    if not key:
        raise RuntimeError(
            "CINEMATIC VISION REQUIRED: GEMINI_API_KEY is missing. "
            "Configure the GitHub Actions secret before generating publishable Reels."
        )

    sampler = frame_sampler or sample_video_frames
    prepared = []
    preliminary = []
    seen = set()
    for path in candidate_paths:
        path = str(path)
        if path in seen:
            continue
        seen.add(path)
        if len(prepared) >= int(max_candidates):
            break
        frames = sampler(path)
        images = [item["image"] for item in frames]
        technical = inspect_frames(images)
        if not technical["passed"]:
            preliminary.append({
                "path": path,
                "accepted": False,
                "technical_score": technical["score"],
                "reason": "V1 technical gate: " + technical["reason"],
            })
            continue
        prepared.append({
            "candidate_id": str(len(prepared) + 1),
            "path": path,
            "frames": frames,
            "technical_score": technical["score"],
        })

    if not prepared:
        return {
            "passed": False,
            "selected_path": None,
            "selected_score": None,
            "model": VISION_MODEL,
            "candidates": preliminary,
            "reason": "No candidate passed the V1 technical footage gate.",
        }

    caller = request_fn or _call_gemini_interactions
    expected_ids = {item["candidate_id"] for item in prepared}
    by_id = {}

    # Keep each provider request small while preserving the full candidate pool.
    # Every candidate is still reviewed; scores are combined and ranked globally.
    for start in range(0, len(prepared), MAX_CANDIDATES_PER_REQUEST):
        batch = prepared[start:start + MAX_CANDIDATES_PER_REQUEST]
        payload = _build_payload(batch, script)
        response = caller(payload, key)
        structured = _extract_structured_result(response)
        reviews = structured.get("candidates")
        if not isinstance(reviews, list):
            raise RuntimeError("Cinematic vision response omitted the candidate review list.")

        batch_ids = {item["candidate_id"] for item in batch}
        batch_reviews = set()
        for review in reviews:
            if not isinstance(review, dict):
                raise RuntimeError("Cinematic vision returned an invalid candidate review.")
            candidate_id = str(review.get("candidate_id", ""))
            if candidate_id not in batch_ids or candidate_id in by_id or candidate_id in batch_reviews:
                raise RuntimeError("Cinematic vision returned an unknown or duplicate candidate ID.")
            by_id[candidate_id] = review
            batch_reviews.add(candidate_id)

        if batch_reviews != batch_ids:
            raise RuntimeError("Cinematic vision did not review every candidate in a request batch.")

    if set(by_id) != expected_ids:
        raise RuntimeError("Cinematic vision did not review every submitted candidate.")

    ranked = list(preliminary)
    accepted = []
    for candidate in prepared:
        review = by_id[candidate["candidate_id"]]
        scores, composite, passed, failed_gates = _score_review(review)
        result = {
            "path": candidate["path"],
            "candidate_id": candidate["candidate_id"],
            "scene_description": str(review.get("scene_description", ""))[:500],
            "scores": scores,
            "score": composite,
            "technical_score": candidate["technical_score"],
            "accepted": passed,
            "failed_gates": failed_gates,
            "risk_flags": [
                str(flag)[:120] for flag in review.get("risk_flags", [])
                if isinstance(flag, str)
            ][:8],
            "reason": str(review.get("reason", ""))[:500],
        }
        ranked.append(result)
        if passed:
            accepted.append(result)

    accepted.sort(key=lambda item: item["score"], reverse=True)
    selected = accepted[0] if accepted else None
    return {
        "passed": selected is not None,
        "selected_path": selected["path"] if selected else None,
        "selected_score": selected["score"] if selected else None,
        "model": VISION_MODEL,
        "candidates": ranked,
        "reason": (
            "Highest-scoring scene passed all visual thresholds."
            if selected else
            "All candidates failed visual relevance, composition or cinematic-quality thresholds."
        ),
    }

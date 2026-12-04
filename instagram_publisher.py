"""Publish an INNER Discipline Reel to the linked Instagram professional account."""
from __future__ import annotations

import json
import os
from io import BytesIO
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "outputs"
REGISTRY_FILE = ROOT / "published_instagram_reels.json"
GRAPH_VERSION = os.getenv("META_GRAPH_API_VERSION", "v27.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
TOKEN_ENV = "INSTAGRAM_ACCESS_TOKEN"
ACCOUNT_ENV = "INSTAGRAM_USER_ID"


class InstagramPublishError(RuntimeError):
    pass


def _json_response(response: Any) -> dict[str, Any]:
    raw = response.read()
    try:
        payload = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstagramPublishError("Meta returned a non-JSON response.") from exc
    if not isinstance(payload, dict):
        raise InstagramPublishError("Meta returned an unexpected response.")
    if payload.get("error"):
        error = payload["error"]
        message = error.get("message", "Unknown Graph API error") if isinstance(error, dict) else str(error)
        code = error.get("code") if isinstance(error, dict) else None
        raise InstagramPublishError(f"Meta Graph API error {code or ''}: {message}".strip())
    return payload


def _post(url: str, fields: dict[str, str], timeout: int = 90) -> dict[str, Any]:
    body = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "User-Agent": "inner-discipline-instagram-publisher/1"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _json_response(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise InstagramPublishError(f"Instagram request failed (HTTP {exc.code}): {detail[:1200]}") from exc
    except urllib.error.URLError as exc:
        raise InstagramPublishError(f"Could not reach Meta: {exc.reason}") from exc


def _get(url: str, fields: dict[str, str], timeout: int = 60) -> dict[str, Any]:
    request_url = url + "?" + urllib.parse.urlencode(fields)
    request = urllib.request.Request(request_url, headers={"User-Agent": "inner-discipline-instagram-publisher/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return _json_response(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise InstagramPublishError(f"Instagram status request failed (HTTP {exc.code}): {detail[:1200]}") from exc
    except urllib.error.URLError as exc:
        raise InstagramPublishError(f"Could not reach Meta: {exc.reason}") from exc



def load_cover_asset(video_path: Path) -> tuple[Path, str]:
    base = video_path.with_suffix("")
    cover_path = Path(f"{base}_cover.png")
    sidecar = Path(f"{base}_cover_host.json")
    if not cover_path.is_file() or cover_path.stat().st_size <= 0:
        raise InstagramPublishError(f"Generated Reel cover is required but missing: {cover_path}")
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InstagramPublishError(
            "No Meta-hosted cover URL was created by the Facebook publishing step."
        ) from exc
    except json.JSONDecodeError as exc:
        raise InstagramPublishError(f"Invalid hosted-cover sidecar: {sidecar}") from exc
    cover_url = str(data.get("cover_url") or "").strip()
    if not cover_url.startswith("https://"):
        raise InstagramPublishError("Hosted Reel cover URL must be a public HTTPS URL.")
    return cover_path, cover_url


def _average_hash(image_bytes: bytes) -> tuple[int, ...]:
    with Image.open(BytesIO(image_bytes)) as image:
        image = ImageOps.fit(image.convert("L"), (8, 8))
        pixels = list(image.getdata())
    average = sum(pixels) / len(pixels)
    return tuple(1 if value >= average else 0 for value in pixels)


def verify_published_cover(media_id: str, cover_path: Path, token: str) -> dict[str, Any]:
    """Read back Instagram's published thumbnail and compare it with our cover artwork."""
    details = _get(
        f"{GRAPH_BASE}/{urllib.parse.quote(media_id, safe='')}",
        {
            "fields": "permalink,media_product_type,thumbnail_url",
            "access_token": token,
        },
    )
    thumbnail_url = str(details.get("thumbnail_url") or "").strip()
    if not thumbnail_url.startswith("https://"):
        raise InstagramPublishError("Instagram did not return a public thumbnail URL for cover verification.")
    request = urllib.request.Request(thumbnail_url, headers={"User-Agent": "inner-discipline-instagram-publisher/1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            remote_bytes = response.read()
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        raise InstagramPublishError(f"Could not read back Instagram's published thumbnail: {exc}") from exc
    try:
        local_bytes = cover_path.read_bytes()
        expected = _average_hash(local_bytes)
        actual = _average_hash(remote_bytes)
    except Exception as exc:
        raise InstagramPublishError(f"Could not compare the published thumbnail with the generated cover: {exc}") from exc
    distance = sum(left != right for left, right in zip(expected, actual))
    print(f"INSTAGRAM COVER VISUAL MATCH: {64 - distance}/64")
    if distance > 14:
        raise InstagramPublishError(
            "Instagram returned a thumbnail, but it does not visually match the generated cover "
            f"(average-hash distance {distance}/64)."
        )
    print("INSTAGRAM COVER VERIFICATION: published thumbnail visually matches generated cover")
    return {"status": "accepted", "thumbnail_url": thumbnail_url, "hash_distance": distance, "permalink": details.get("permalink")}



def metadata_for(video_path: Path) -> dict[str, str]:
    base = video_path.with_suffix("")
    title_path = Path(f"{base}_title.txt")
    caption_path = Path(f"{base}_caption.txt")
    title = title_path.read_text(encoding="utf-8").strip() if title_path.exists() else "INNER Discipline"
    caption = caption_path.read_text(encoding="utf-8").strip() if caption_path.exists() else title
    return {"title": title[:100], "caption": (caption or title)[:2200]}


def find_latest_video(output_dir: Path = OUTPUT_DIR) -> Path:
    candidates = [p for p in output_dir.glob("*.mp4") if p.is_file() and p.stat().st_size > 0]
    if not candidates:
        raise InstagramPublishError(f"No non-empty MP4 was found in {output_dir}.")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def load_registry() -> list[dict[str, Any]]:
    if not REGISTRY_FILE.exists():
        return []
    try:
        data = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InstagramPublishError(f"{REGISTRY_FILE.name} contains invalid JSON.") from exc
    if not isinstance(data, list):
        raise InstagramPublishError(f"{REGISTRY_FILE.name} must contain a JSON list.")
    return data


def upload_binary(upload_uri: str, video_path: Path, token: str) -> dict[str, Any]:
    size = video_path.stat().st_size
    request = urllib.request.Request(
        upload_uri,
        data=video_path.read_bytes(),
        headers={
            "Authorization": f"OAuth {token}",
            "Content-Type": "application/octet-stream",
            "offset": "0",
            "file_size": str(size),
            "User-Agent": "inner-discipline-instagram-publisher/1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            payload = _json_response(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise InstagramPublishError(f"Instagram video upload failed (HTTP {exc.code}): {detail[:1200]}") from exc
    except urllib.error.URLError as exc:
        raise InstagramPublishError(f"Instagram video upload connection failed: {exc.reason}") from exc
    if payload.get("success") is False:
        raise InstagramPublishError(f"Instagram rejected the video upload: {payload}")
    return payload


def publish_reel(
    video_path: Path,
    account_id: str,
    token: str,
    caption: str,
    cover_url: str,
    cover_path: Path,
) -> dict[str, Any]:
    if video_path.suffix.lower() != ".mp4" or not video_path.is_file() or video_path.stat().st_size <= 0:
        raise InstagramPublishError("The selected video must be a non-empty MP4 file.")
    if not cover_url.startswith("https://"):
        raise InstagramPublishError("A public HTTPS cover_url is required for Instagram Reels.")

    container = _post(f"{GRAPH_BASE}/{urllib.parse.quote(account_id, safe='')}/media", {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
        "share_to_feed": "true",
        "cover_url": cover_url,
        "access_token": token,
    })
    container_id = str(container.get("id") or "")
    if not container_id:
        raise InstagramPublishError(f"Meta did not return a media container ID: {container}")
    upload_uri = str(container.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{container_id}")
    if not upload_uri.startswith("https://rupload.facebook.com/"):
        raise InstagramPublishError("Meta returned an unexpected Instagram upload URI.")

    upload_binary(upload_uri, video_path, token)

    status_url = f"{GRAPH_BASE}/{urllib.parse.quote(container_id, safe='')}"
    status = {}
    for attempt in range(20):
        status = _get(status_url, {"fields": "status_code,status", "access_token": token})
        code = str(status.get("status_code") or "").upper()
        if code == "FINISHED":
            break
        if code in {"ERROR", "EXPIRED"}:
            raise InstagramPublishError(f"Instagram Reel processing failed: {status.get('status') or code}")
        time.sleep(15)
    else:
        raise InstagramPublishError(f"Instagram Reel did not finish processing in time: {status}")

    published = _post(f"{GRAPH_BASE}/{urllib.parse.quote(account_id, safe='')}/media_publish", {
        "creation_id": container_id,
        "access_token": token,
    })
    media_id = str(published.get("id") or "")
    if not media_id:
        raise InstagramPublishError(f"Meta did not confirm Instagram publication: {published}")

    result = {
        "media_id": media_id,
        "container_id": container_id,
        "permalink": None,
        "cover_status": "pending",
        "cover_error": None,
    }
    try:
        verification = verify_published_cover(media_id, cover_path, token)
        result["cover_status"] = verification["status"]
        result["permalink"] = verification.get("permalink")
        result["cover_thumbnail_url"] = verification.get("thumbnail_url")
        result["cover_hash_distance"] = verification.get("hash_distance")
    except InstagramPublishError as exc:
        result["cover_error"] = str(exc)
        print("INSTAGRAM COVER NOT VERIFIED:", result["cover_error"])
        try:
            details = _get(f"{GRAPH_BASE}/{urllib.parse.quote(media_id, safe='')}", {
                "fields": "permalink",
                "access_token": token,
            })
            result["permalink"] = details.get("permalink")
        except InstagramPublishError:
            pass
    return result


def register_publication(video_path: Path, result: dict[str, Any]) -> None:
    registry = load_registry()
    relative_video = str(video_path.resolve().relative_to(ROOT))
    output_base = str(Path(relative_video).with_suffix(""))
    if any(row.get("output_base") == output_base for row in registry):
        raise InstagramPublishError("This generated video is already registered as published on Instagram.")
    registry.append({
        "media_id": str(result["media_id"]),
        "container_id": str(result["container_id"]),
        "permalink": result.get("permalink"),
        "output_base": output_base,
        "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cover_status": result.get("cover_status", "pending"),
        "cover_error": result.get("cover_error"),
        "cover_hash_distance": result.get("cover_hash_distance"),
    })
    REGISTRY_FILE.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def update_cover_registry(video_path: Path, status: str, error: str | None = None, hash_distance: int | None = None) -> None:
    registry = load_registry()
    relative_video = str(video_path.resolve().relative_to(ROOT))
    output_base = str(Path(relative_video).with_suffix(""))
    for row in registry:
        if row.get("output_base") == output_base:
            row["cover_status"] = status
            row["cover_error"] = error
            row["cover_hash_distance"] = hash_distance
            break
    REGISTRY_FILE.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    token = os.getenv(TOKEN_ENV, "").strip()
    account_id = os.getenv(ACCOUNT_ENV, "").strip()
    if not token or not account_id:
        raise InstagramPublishError(f"Missing {TOKEN_ENV} or {ACCOUNT_ENV}. Configure both in GitHub Actions.")
    video_path = find_latest_video()
    relative_base = str(video_path.resolve().relative_to(ROOT).with_suffix(""))
    cover_path, cover_url = load_cover_asset(video_path)
    existing = next((row for row in load_registry() if row.get("output_base") == relative_base), None)
    if existing:
        if existing.get("cover_status") == "accepted":
            print(f"SKIPPED: {video_path.name} is already published and its Instagram cover is verified.")
            return 0
        try:
            verification = verify_published_cover(str(existing["media_id"]), cover_path, token)
            update_cover_registry(video_path, "accepted", hash_distance=verification.get("hash_distance"))
            print("INSTAGRAM COVER RETRY: published thumbnail now matches generated cover; no duplicate Reel created.")
            return 0
        except InstagramPublishError as exc:
            update_cover_registry(video_path, "pending", str(exc))
            raise
    metadata = metadata_for(video_path)
    print(f"Publishing {video_path.name} to Instagram with the generated custom cover...")
    result = publish_reel(video_path, account_id, token, metadata["caption"], cover_url, cover_path)
    register_publication(video_path, result)
    print(json.dumps({
        "status": "published",
        "instagram_media_id": result["media_id"],
        "permalink": result.get("permalink"),
        "cover_status": result["cover_status"],
        "cover_error": result.get("cover_error"),
        "file": video_path.name,
        "registry": REGISTRY_FILE.name,
    }, ensure_ascii=False, indent=2))
    if result["cover_status"] != "accepted":
        raise InstagramPublishError(
            "Instagram Reel was published, but its custom cover was not visually verified. "
            "The publication ID is saved; rerun this publisher to verify the cover without duplicating the Reel. "
            + str(result.get("cover_error") or "")
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except InstagramPublishError as exc:
        print(f"INSTAGRAM PUBLISH FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)

"""Unit tests for the V4 Pixabay photo acquisition layer."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import pixabay_acquisition_v4 as acquisition
import v4_creative_intelligence as creative


class FakeResponse:
    def __init__(self, data):
        self.data = data
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, size=-1):
        return self.data if size < 0 else self.data[:size]


class PixabayAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = creative.build_creative_briefs({"schema_version": 1, "observations": []})
        self.calls = []
        self.image_bytes = self._image_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _image_bytes():
        stream = io.BytesIO()
        image = Image.new("RGB", (900, 1400), (18, 8, 12))
        draw = ImageDraw.Draw(image)
        for x in range(0, 900, 20):
            shade = min(150, 18 + int(130 * x / 900))
            draw.rectangle((x, 0, x + 19, 1400), fill=(shade, shade, shade))
        image.save(stream, format="JPEG")
        return stream.getvalue()

    def _opener(self, request, timeout=0):
        url = request.full_url
        self.calls.append(url)
        if "pixabay.com/api/?" in url:
            query = __import__("urllib.parse", fromlist=["parse_qs"]).parse_qs(
                __import__("urllib.parse", fromlist=["urlparse"]).urlparse(url).query
            ).get("q", [""])[0]
            image_id = abs(hash(query)) % 100000 + len(self.calls)
            hit = {
                "id": image_id, "largeImageURL": f"https://cdn.pixabay.com/photo/{image_id}.jpg",
                "pageURL": f"https://pixabay.com/photos/{image_id}/",
                "user": "sample-contributor",
                "tags": (
                    "man hand journal writing notebook" if "journal" in query or "journaling" in query else
                    "man portrait mirror" if "mirror" in query else
                    "african man male deadlifting deadlift barbell gym fitness training black" if "deadlift" in query else
                    "african man male gym fitness training" if "athlete training gym" in query else
                    "african man male gym fitness training" if "training" in query or "workout" in query else
                    "man working portrait" if "working in dark cinematic" in query else
                    "hand checklist task check" if "checklist" in query else
                    "african man portrait cinematic"
                ),
                "imageWidth": 900, "imageHeight": 1400,
            }
            return FakeResponse(json.dumps({"hits": [hit]}).encode())
        return FakeResponse(self.image_bytes)

    def test_acquires_exactly_four_distinct_downloaded_photos(self):
        self.assertTrue(self.bundle["briefs"]["photo"]["visual_search_query"])
        result = acquisition.acquire_v4_photos(
            self.bundle, self.root / "downloads", api_key="test-key",
            cache_dir=self.root / "cache", opener=self._opener)
        self.assertEqual(result["image_count"], 4)
        self.assertEqual(len(result["stories"]), 3)
        self.assertEqual(len({result["photo"]["pixabay_id"],
                              *[item["pixabay_id"] for item in result["stories"]]}), 4)
        self.assertTrue(Path(result["photo"]["path"]).is_file())
        self.assertEqual(len(list((self.root / "downloads").glob("*.jpg"))), 4)
        self.assertTrue(all(item["source"] == "Pixabay" for item in result["stories"]))
        frames = self.bundle["briefs"]["story"]["structure"]["frames"]
        self.assertEqual(frames[2]["visual_direction"], self.bundle["briefs"]["story"]["visual_direction"])
        self.assertIn("notebook", frames[2]["avoid_visual_tags"])
        self.assertIn("boxing", frames[2]["avoid_visual_tags"])
        self.assertNotIn("fashion", frames[1]["avoid_visual_tags"])
        self.assertNotIn("boxing", frames[1]["avoid_visual_tags"])
        self.assertEqual(
            frames[1]["visual_search_query"],
            "African male hooded portrait, dark low-key cinematic lighting",
        )
        self.assertEqual(frames[2]["require_visual_tags_any"], ["man", "male", "men"])
        self.assertNotIn("african", frames[2]["require_visual_tags_any"])
        self.assertNotIn("black", frames[2]["require_visual_tags_any"])
        self.assertIn("dark industrial gym", frames[2]["visual_search_query"])
        self.assertLessEqual(len(frames[2]["visual_search_query"]), 100)

    def test_skips_bright_flat_candidate_and_uses_next_qualified_image(self):
        bright = io.BytesIO()
        Image.new("RGB", (900, 1400), (235, 225, 215)).save(bright, format="JPEG")
        bright_bytes = bright.getvalue()
        dark_bytes = self.image_bytes

        def opener(request, timeout=0):
            return FakeResponse(bright_bytes if "bright.jpg" in request.full_url else dark_bytes)

        hits = [
            {"id": 11, "largeImageURL": "https://cdn.pixabay.com/bright.jpg",
             "tags": "man portrait cinematic"},
            {"id": 12, "largeImageURL": "https://cdn.pixabay.com/dark.jpg",
             "tags": "man portrait cinematic"},
        ]
        used = set()
        selected = acquisition._acquire_qualified_photo(
            hits, used, "photo", self.root / "selected.jpg", opener
        )
        self.assertEqual(selected["pixabay_id"], 12)
        self.assertEqual(used, {12})
        self.assertTrue(selected["visual_quality"])

    def test_rejects_smoking_and_other_conflicting_visual_tags(self):
        unsafe = {"tags": "portrait male smoking cigarette nicotine"}
        safe = {"tags": "man training discipline portrait"}
        self.assertIsNotNone(acquisition._hit_rejection_reason(unsafe))
        self.assertIsNone(acquisition._hit_rejection_reason(safe))

    def test_story_hook_rejects_bright_fashion_direction_and_keeps_dark_seated_subject(self):
        frames = self.bundle["briefs"]["story"]["structure"]["frames"]
        fashion = {"tags": "fashion style culture africa model bold fabric pattern man"}
        dark_seated = {"tags": "african man male seated dark portrait black clothing"}
        self.assertIsNotNone(acquisition._story_relevance_reason(
            fashion, "hook", avoid_tags=frames[0]["avoid_visual_tags"],
            required_tags_any=frames[0]["require_visual_tags_any"]))
        self.assertIsNone(acquisition._story_relevance_reason(
            dark_seated, "hook", avoid_tags=frames[0]["avoid_visual_tags"],
            required_tags_any=frames[0]["require_visual_tags_any"]))
        self.assertIn("seated", frames[0]["visual_search_query"])
        self.assertIn("dark cinematic", frames[0]["visual_search_query"])

    def test_story_action_rejects_camera_and_unrelated_task_for_deadlift_brief(self):
        camera = {"tags": "camera lens photography equipment"}
        checklist = {"tags": "man male checklist task writing"}
        deadlift = {"tags": "African Black man male deadlifting deadlift barbell gym"}
        self.assertIsNotNone(acquisition._story_relevance_reason(camera, "action"))
        self.assertIsNotNone(acquisition._story_relevance_reason(checklist, "action"))
        self.assertIsNone(acquisition._story_relevance_reason(deadlift, "action"))
        selected = acquisition._select_hit([
            {"id": 1, "largeImageURL": "https://cdn.pixabay.com/camera.jpg",
             "tags": camera["tags"]},
            {"id": 2, "largeImageURL": "https://cdn.pixabay.com/checklist.jpg",
             "tags": checklist["tags"]},
            {"id": 3, "largeImageURL": "https://cdn.pixabay.com/deadlift.jpg",
             "tags": deadlift["tags"]},
        ], set(), role="action")
        self.assertEqual(selected["id"], 3)

    def test_story_action_rejects_boxing_and_static_poses_and_requires_visible_training(self):
        frames = self.bundle["briefs"]["story"]["structure"]["frames"]
        boxing = {"tags": "boxer kickboxer fist ufc fight male black boxing towel gloves"}
        static_pose = {"tags": "african man male black gym fitness exercise training"}
        lifting_action = {"tags": "african man male black deadlifting deadlift barbell gym fitness training"}
        avoid = frames[2]["avoid_visual_tags"]
        required = frames[2]["require_visual_tags_any"]
        self.assertIsNotNone(acquisition._story_relevance_reason(
            boxing, "action", avoid_tags=avoid, required_tags_any=required))
        self.assertIsNotNone(acquisition._story_relevance_reason(
            static_pose, "action", avoid_tags=avoid, required_tags_any=required))
        self.assertIsNone(acquisition._story_relevance_reason(
            lifting_action, "action", avoid_tags=avoid, required_tags_any=required))
        selected = acquisition._select_hit([
            {"id": 31, "largeImageURL": "https://cdn.pixabay.com/boxing.jpg",
             "tags": boxing["tags"]},
            {"id": 32, "largeImageURL": "https://cdn.pixabay.com/static-pose.jpg",
             "tags": static_pose["tags"]},
            {"id": 33, "largeImageURL": "https://cdn.pixabay.com/lifting-weights.jpg",
             "tags": lifting_action["tags"]},
        ], set(), role="action", avoid_tags=avoid, required_tags_any=required)
        self.assertEqual(selected["id"], 33)
        self.assertIn("deadlifting", frames[2]["visual_search_query"])
        self.assertIn("dark industrial gym", frames[2]["visual_search_query"])
        self.assertIn("unbranded", frames[2]["visual_search_query"])
        self.assertIn("adidas", frames[2]["avoid_visual_tags"])
        self.assertIn("logo", frames[2]["avoid_visual_tags"])

    def test_story_action_rejects_red_background_even_when_metadata_looks_relevant(self):
        red = io.BytesIO()
        image = Image.new("RGB", (900, 1400), (180, 35, 25))
        draw = ImageDraw.Draw(image)
        for x in range(0, 900, 20):
            shade = min(150, 18 + int(130 * x / 900))
            draw.rectangle((x, 0, x + 19, 1400), fill=(shade, 0, 0))
        image.save(red, format="JPEG")
        red_bytes = red.getvalue()
        neutral_bytes = self.image_bytes

        def opener(request, timeout=0):
            return FakeResponse(red_bytes if "red.jpg" in request.full_url else neutral_bytes)

        hits = [
            {"id": 5350078, "largeImageURL": "https://cdn.pixabay.com/red.jpg",
             "tags": "african man male workout gym fitness deadlifting deadlift barbell"},
            {"id": 99, "largeImageURL": "https://cdn.pixabay.com/neutral.jpg",
             "tags": "african man male deadlifting deadlift barbell gym training"},
        ]
        selected = acquisition._acquire_qualified_photo(
            hits, set(), "action", self.root / "story3.jpg", opener,
            required_tags_any=["man", "male", "men"],
            required_action_tags_any=["deadlift", "deadlifting"],
        )
        self.assertEqual(selected["pixabay_id"], 99)
        self.assertLessEqual(
            selected["visual_quality"]["red_pixel_share"],
            acquisition.MAX_ACTION_RED_SHARE,
        )

    def test_story_action_requires_specific_weightlifting_metadata_for_story_three(self):
        required = ["deadlift", "deadlifting"]
        male_portrait = {"tags": "african man male portrait black clothing"}
        generic_gym = {"tags": "african man male gym fitness training workout"}
        unrelated_task = {"tags": "man male checklist task writing"}
        real_lift = {"tags": "african man male deadlifting deadlift barbell gym training"}
        for candidate in (male_portrait, generic_gym, unrelated_task):
            self.assertIsNotNone(acquisition._story_relevance_reason(
                candidate, "action", required_tags_any=["man", "male", "men"],
                required_action_tags_any=required))
        self.assertIsNone(acquisition._story_relevance_reason(
            real_lift, "action", required_tags_any=["man", "male", "men"],
            required_action_tags_any=required))

    def test_story_action_rejects_bicep_curl_and_generic_weightlifting_tags(self):
        required = ["man", "male", "men"]
        for tags in (
            "african man male bicep curl weights gym",
            "african man male weightlifting barbell gym",
            "african man male dumbbell strength training",
        ):
            self.assertIsNotNone(acquisition._story_relevance_reason(
                {"tags": tags}, "action", required_tags_any=required,
                required_action_tags_any=["deadlift", "deadlifting"]))
        deadlift = {"tags": "african man male deadlifting deadlift barbell gym"}
        self.assertIsNone(acquisition._story_relevance_reason(
            deadlift, "action", required_tags_any=required,
            required_action_tags_any=["deadlift", "deadlifting"]))

    def test_action_candidate_ranking_prefers_specific_lifting_metadata(self):
        portrait = {"tags": "man male portrait"}
        generic = {"tags": "man male gym fitness training"}
        lifting = {"tags": "African Black man male deadlifting deadlift barbell gym strength training"}
        self.assertGreater(acquisition._metadata_relevance_score(lifting, "action"),
                           acquisition._metadata_relevance_score(generic, "action"))
        self.assertGreater(acquisition._metadata_relevance_score(generic, "action"),
                           acquisition._metadata_relevance_score(portrait, "action"))

    def test_story_action_rejects_isolated_hand_without_male_protagonist(self):
        hand_only = {"tags": "hand touch art symbolism"}
        male_actor = {"tags": "African man male portrait working"}
        deadlift_actor = {"tags": "African man male deadlifting deadlift barbell working"}
        self.assertIsNotNone(acquisition._story_relevance_reason(hand_only, "action"))
        self.assertIsNotNone(acquisition._story_relevance_reason(male_actor, "action"))
        self.assertIsNone(acquisition._story_relevance_reason(deadlift_actor, "action"))

    def test_story_action_requires_male_metadata_but_human_review_verifies_ethnicity(self):
        generic = {"tags": "woman female gym deadlifting deadlift"}
        male = {"tags": "man male gym deadlifting deadlift"}
        african_male = {"tags": "African Black man male gym deadlifting deadlift"}
        required = ["man", "male", "men"]
        self.assertIsNotNone(acquisition._story_relevance_reason(
            generic, "action", required_tags_any=required))
        self.assertIsNone(acquisition._story_relevance_reason(
            male, "action", required_tags_any=required))
        self.assertIsNone(acquisition._story_relevance_reason(
            african_male, "action", required_tags_any=required))
        self.assertIsNotNone(acquisition._story_relevance_reason(
            generic, "action", required_tags_any=required))
        self.assertIsNotNone(acquisition._story_relevance_reason(
            {"tags": "man male portrait"}, "action", required_tags_any=required))

    def test_pexels_normalizes_action_metadata_and_restricts_download_host(self):
        payload = {
            "photos": [{
                "id": 7654, "url": "https://www.pexels.com/photo/7654/",
                "photographer": "Contributor", "alt": "African man male deadlifting deadlift barbell gym",
                "width": 900, "height": 1400,
                "src": {"large2x": "https://images.pexels.com/photos/7654/photo.jpeg"},
            }]
        }
        def opener(request, timeout=0):
            self.assertEqual(request.get_header("Authorization"), "pexels-test-key")
            return FakeResponse(json.dumps(payload).encode())
        hits = acquisition._search_pexels("African man deadlifting", "pexels-test-key", opener)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["provider"], "Pexels")
        self.assertIn("deadlifting", hits[0]["tags"])
        self.assertIsNone(acquisition._story_relevance_reason(hits[0], "action"))
        asset = acquisition._download(hits[0], self.root / "pexels.jpg", lambda request, timeout=0: FakeResponse(self.image_bytes))
        self.assertEqual(asset["source"], "Pexels")
        self.assertEqual(asset["pexels_id"], "pexels:7654")
        self.assertTrue(Path(asset["path"]).is_file())

    def test_pexels_story_three_fallback_is_used_only_when_pixabay_has_no_deadlift_candidate(self):
        def opener(request, timeout=0):
            if "api.pexels.com/v1/search" in request.full_url:
                payload = {"photos": [{
                    "id": 7654, "url": "https://www.pexels.com/photo/7654/",
                    "photographer": "Contributor",
                    "alt": "African man male deadlifting deadlift barbell gym fitness training",
                    "width": 900, "height": 1400,
                    "src": {"large2x": "https://images.pexels.com/photos/7654/photo.jpeg"},
                }]}
                return FakeResponse(json.dumps(payload).encode())
            if "pixabay.com/api/?" in request.full_url:
                parsed = __import__("urllib.parse", fromlist=["parse_qs"]).parse_qs(
                    __import__("urllib.parse", fromlist=["urlparse"]).urlparse(request.full_url).query
                )
                query = parsed.get("q", [""])[0]
                if "deadlift" in query.lower() or "deadlifting" in query.lower():
                    hit = {
                        "id": abs(hash(query)) % 100000 + 1,
                        "largeImageURL": "https://cdn.pixabay.com/generic-gym.jpg",
                        "pageURL": "https://pixabay.com/photos/generic/",
                        "user": "Pixabay contributor",
                        "tags": "african man male gym fitness training workout",
                        "imageWidth": 900, "imageHeight": 1400,
                    }
                    return FakeResponse(json.dumps({"hits": [hit]}).encode())
            return self._opener(request, timeout)
        result = acquisition.acquire_v4_photos(
            self.bundle, self.root / "mixed-downloads", api_key="pixabay-test-key",
            pexels_api_key="pexels-test-key", cache_dir=self.root / "mixed-cache",
            opener=opener,
        )
        action = result["stories"][2]
        self.assertEqual(action["source"], "Pexels")
        self.assertEqual(action["pexels_id"], "pexels:7654")
        self.assertEqual(result["image_count"], 4)
        self.assertEqual(result["source"], "Mixed")

    def test_openverse_oauth_uses_form_encoded_client_credentials(self):
        captured = {}
        def opener(request, timeout=0):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["content_type"] = request.get_header("Content-type")
            captured["body"] = request.data.decode("ascii")
            return FakeResponse(json.dumps({"access_token": "opaque-test-token"}).encode())
        token = acquisition._openverse_access_token("client-id", "client-secret", opener)
        self.assertEqual(token, "opaque-test-token")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["content_type"], "application/x-www-form-urlencoded")
        from urllib.parse import parse_qs
        form = parse_qs(captured["body"])
        self.assertEqual(form["grant_type"], ["client_credentials"])
        self.assertEqual(form["client_id"], ["client-id"])
        self.assertEqual(form["client_secret"], ["client-secret"])

    def test_openverse_search_sends_bearer_token_when_configured(self):
        def opener(request, timeout=0):
            self.assertEqual(request.get_header("Authorization"), "Bearer safe-token")
            return FakeResponse(json.dumps({"results": []}).encode())
        self.assertEqual(
            acquisition._search_openverse("deadlift", opener, access_token="safe-token"),
            [],
        )

    def test_openverse_search_requires_commercial_license_and_normalizes_attribution(self):
        image_id = "4bc43a04-ef46-4544-a0c1-63c63f56e276"
        payload = {"results": [{
            "id": image_id, "title": "African Black male deadlifting barbell",
            "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:deadlift.jpg",
            "creator": "Photographer", "creator_url": "https://example.org/creator",
            "license": "by", "license_version": "4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Photo by Photographer, CC BY 4.0",
            "source": "wikimedia", "width": 900, "height": 1400,
            "tags": [{"name": "African"}, {"name": "Black"}, {"name": "man"},
                     {"name": "deadlift"}, {"name": "barbell"}],
        }, {
            "id": "nc-only", "license": "by-nc", "tags": [{"name": "deadlift"}],
        }]}
        def opener(request, timeout=0):
            self.assertIn("license_type=commercial", request.full_url)
            return FakeResponse(json.dumps(payload).encode())
        hits = acquisition._search_openverse("African Black male deadlift", opener)
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["provider"], "Openverse")
        self.assertEqual(hit["license"], "by")
        self.assertIn(image_id, hit["largeImageURL"])
        self.assertEqual(hit["creator_url"], "https://example.org/creator")
        self.assertIsNone(acquisition._story_relevance_reason(hit, "action"))

    def test_openverse_download_uses_only_trusted_api_host_and_records_license(self):
        image_id = "4bc43a04-ef46-4544-a0c1-63c63f56e276"
        hit = {
            "id": "openverse:" + image_id,
            "largeImageURL": f"https://api.openverse.org/v1/images/{image_id}/thumb/?full_size=true",
            "pageURL": "https://commons.wikimedia.org/wiki/File:deadlift.jpg",
            "user": "Photographer", "creator_url": "https://example.org/creator",
            "tags": "African Black man deadlifting deadlift barbell",
            "provider": "Openverse", "license": "by", "license_version": "4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Photo by Photographer, CC BY 4.0", "provider_source": "wikimedia",
        }
        asset = acquisition._download(hit, self.root / "openverse.jpg",
                                       lambda request, timeout=0: FakeResponse(self.image_bytes))
        self.assertEqual(asset["source"], "Openverse")
        self.assertEqual(asset["openverse_id"], "openverse:" + image_id)
        self.assertEqual(asset["license"], "by")
        self.assertTrue(Path(asset["path"]).is_file())
        bad = dict(hit, largeImageURL="https://evil.example/image.jpg")
        with self.assertRaises(acquisition.PixabayAcquisitionError):
            acquisition._download(bad, self.root / "bad.jpg",
                                  lambda request, timeout=0: FakeResponse(self.image_bytes))

    def test_wikimedia_commons_filters_licenses_and_normalizes_deadlift_metadata(self):
        payload = {"query": {"pages": [{
            "pageid": 9876, "title": "File:African man deadlifting a barbell.jpg",
            "categories": [{"title": "Category:Deadlift"}, {"title": "Category:Men"}],
            "imageinfo": [{
                "url": "https://upload.wikimedia.org/wikipedia/commons/a/a1/deadlift.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:deadlift.jpg",
                "width": 900, "height": 1400,
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                    "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                    "Artist": {"value": "<a href='https://example.org/artist'>Contributor</a>"},
                    "Attribution": {"value": "Photo by Contributor, CC BY-SA 4.0"},
                    "ImageDescription": {"value": "African man deadlifting a barbell"},
                },
            }],
        }, {
            "pageid": 9877, "title": "File:Unlicensed image.jpg",
            "imageinfo": [{
                "url": "https://upload.wikimedia.org/wikipedia/commons/a/a1/unlicensed.jpg",
                "descriptionurl": "https://commons.wikimedia.org/wiki/File:unlicensed.jpg",
                "width": 900, "height": 1400,
                "extmetadata": {"LicenseShortName": {"value": "CC BY-NC 4.0"}},
            }],
        }]}}
        def opener(request, timeout=0):
            self.assertIn("commons.wikimedia.org/w/api.php", request.full_url)
            self.assertTrue(request.get_header("User-agent") or request.get_header("User-Agent"))
            return FakeResponse(json.dumps(payload).encode())
        hits = acquisition._search_wikimedia("deadlift barbell man", opener)
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit["provider"], "Wikimedia Commons")
        self.assertEqual(hit["license"], "CC BY-SA 4.0")
        self.assertIn("deadlift", hit["tags"].lower())
        self.assertIsNone(acquisition._story_relevance_reason(hit, "action"))
        asset = acquisition._download(
            hit, self.root / "wikimedia.jpg",
            lambda request, timeout=0: FakeResponse(self.image_bytes),
        )
        self.assertEqual(asset["source"], "Wikimedia Commons")
        self.assertEqual(asset["wikimedia_id"], "wikimedia:9876")
        self.assertTrue(Path(asset["path"]).is_file())

    def test_keyless_acquisition_falls_back_to_wikimedia_when_openverse_is_unauthorized(self):
        from urllib.parse import parse_qs, urlparse
        from urllib.error import HTTPError
        next_id = 10000

        def opener(request, timeout=0):
            nonlocal next_id
            url = request.full_url
            if "api.openverse.org/v1/images/?" in url:
                raise HTTPError(url, 401, "Unauthorized", None, None)
            if "commons.wikimedia.org/w/api.php?" in url:
                query = parse_qs(urlparse(url).query).get("gsrsearch", [""])[0].lower()
                if "deadlift" in query:
                    tags = "African man male deadlifting deadlift barbell gym"
                    title = "File:African man deadlifting barbell.jpg"
                    categories = ["Category:Deadlift", "Category:Men"]
                else:
                    tags = "African man male seated portrait working"
                    title = "File:African man seated portrait.jpg"
                    categories = ["Category:Men", "Category:Portraits"]
                next_id += 1
                page = {
                    "pageid": next_id, "title": title,
                    "categories": [{"title": item} for item in categories],
                    "imageinfo": [{
                        "url": f"https://upload.wikimedia.org/wikipedia/commons/{next_id}.jpg",
                        "descriptionurl": f"https://commons.wikimedia.org/wiki/{title.replace(' ', '_')}",
                        "width": 900, "height": 1400,
                        "extmetadata": {
                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                            "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0/"},
                            "Artist": {"value": "Contributor"},
                            "Attribution": {"value": "Photo by Contributor, CC BY-SA 4.0"},
                            "ImageDescription": {"value": tags},
                        },
                    }],
                }
                pages = [page]
                if "deadlift" not in query:
                    for _ in range(7):
                        next_id += 1
                        pages.append({
                            **page,
                            "pageid": next_id,
                            "title": f"File:African man male portrait {next_id}.jpg",
                            "imageinfo": [{
                                **page["imageinfo"][0],
                                "url": f"https://upload.wikimedia.org/wikipedia/commons/{next_id}.jpg",
                                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{next_id}.jpg",
                            }],
                        })
                return FakeResponse(json.dumps({"query": {"pages": pages}}).encode())
            if "upload.wikimedia.org" in url:
                return FakeResponse(self.image_bytes)
            raise AssertionError(f"Unexpected keyless provider request: {url}")

        with patch.dict("os.environ", {}, clear=True):
            result = acquisition.acquire_v4_photos(
                self.bundle, self.root / "wikimedia-keyless",
                cache_dir=self.root / "wikimedia-cache", opener=opener,
            )
        self.assertEqual(result["image_count"], 4)
        self.assertEqual(result["sources"], ["Wikimedia Commons"])
        self.assertEqual(len({result["photo"]["wikimedia_id"],
                              *[item["wikimedia_id"] for item in result["stories"]]}), 4)

    def test_keyless_openverse_fallback_runs_after_pixabay_rejects_story_three(self):
        image_id = "4bc43a04-ef46-4544-a0c1-63c63f56e276"
        openverse_payload = {"results": [{
            "id": image_id, "title": "African Black male deadlifting barbell",
            "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:deadlift.jpg",
            "creator": "Photographer", "creator_url": "https://example.org/creator",
            "license": "by", "license_version": "4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "Photo by Photographer, CC BY 4.0",
            "source": "wikimedia", "width": 900, "height": 1400,
            "tags": [{"name": "African"}, {"name": "Black"}, {"name": "man"},
                     {"name": "deadlift"}, {"name": "barbell"}, {"name": "gym"}],
        }]}
        def opener(request, timeout=0):
            url = request.full_url
            if "api.openverse.org/v1/images/?" in url:
                return FakeResponse(json.dumps(openverse_payload).encode())
            if "api.openverse.org/v1/images/" in url:
                return FakeResponse(self.image_bytes)
            if "pixabay.com/api/?" in url:
                parsed = __import__("urllib.parse", fromlist=["parse_qs"]).parse_qs(
                    __import__("urllib.parse", fromlist=["urlparse"]).urlparse(url).query
                )
                query = parsed.get("q", [""])[0]
                if "deadlift" in query.lower():
                    hit = {
                        "id": abs(hash(query)) % 100000 + 1,
                        "largeImageURL": "https://cdn.pixabay.com/non-african-deadlift.jpg",
                        "pageURL": "https://pixabay.com/photos/non-african-deadlift/",
                        "user": "Contributor",
                        "tags": "deadlifting deadlift barbell gym",
                        "imageWidth": 900, "imageHeight": 1400,
                    }
                    return FakeResponse(json.dumps({"hits": [hit]}).encode())
            return self._opener(request, timeout)

        result = acquisition.acquire_v4_photos(
            self.bundle, self.root / "openverse-fallback",
            api_key="pixabay-test-key", cache_dir=self.root / "openverse-cache",
            opener=opener,
        )
        action = result["stories"][2]
        self.assertEqual(action["source"], "Openverse")
        self.assertEqual(action["license"], "by")
        self.assertEqual(action["openverse_id"], "openverse:" + image_id)
        self.assertEqual(action["attribution"], "Photo by Photographer, CC BY 4.0")
        self.assertEqual(result["image_count"], 4)
        self.assertIn("Openverse", result["sources"])

    def test_missing_key_uses_openverse_and_still_fails_closed_without_qualified_results(self):
        def opener(request, timeout=0):
            if "api.openverse.org/v1/images/?" in request.full_url:
                return FakeResponse(json.dumps({"results": []}).encode())
            return FakeResponse(self.image_bytes)
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(acquisition.PixabayAcquisitionError):
                acquisition.acquire_v4_photos(
                    self.bundle, self.root / "out", cache_dir=self.root / "cache",
                    opener=opener,
                )

    def test_keyless_openverse_can_supply_all_four_distinct_qualified_images(self):
        from urllib.parse import parse_qs, urlparse
        openverse_searches = 0
        def opener(request, timeout=0):
            nonlocal openverse_searches
            url = request.full_url
            if "api.openverse.org/v1/images/?" in url:
                openverse_searches += 1
                query = parse_qs(urlparse(url).query).get("q", [""])[0].lower()
                if "deadlift" in query:
                    tags = ["African", "Black", "man", "male", "deadlift", "deadlifting", "barbell", "gym"]
                elif "seated" in query or "hook" in query or "portrait" in query:
                    tags = ["African", "man", "male", "seated", "dark", "portrait"]
                elif "working" in query or "reflection" in query:
                    tags = ["man", "male", "working", "discipline", "portrait"]
                else:
                    tags = ["man", "male", "discipline", "cinematic", "portrait"]
                image_id = f"keyless-{openverse_searches}"
                payload = {"results": [{
                    "id": image_id, "title": " ".join(tags),
                    "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:test.jpg",
                    "creator": "Contributor", "creator_url": "https://example.org/creator",
                    "license": "by", "license_version": "4.0",
                    "license_url": "https://creativecommons.org/licenses/by/4.0/",
                    "attribution": "Photo by Contributor, CC BY 4.0",
                    "source": "wikimedia", "width": 900, "height": 1400,
                    "tags": [{"name": tag} for tag in tags],
                }]}
                return FakeResponse(json.dumps(payload).encode())
            if "api.openverse.org/v1/images/" in url:
                return FakeResponse(self.image_bytes)
            raise AssertionError(f"Unexpected provider request: {url}")

        with patch.dict("os.environ", {}, clear=True):
            result = acquisition.acquire_v4_photos(
                self.bundle, self.root / "keyless", cache_dir=self.root / "cache",
                opener=opener,
            )
        self.assertEqual(result["image_count"], 4)
        self.assertEqual(len({result["photo"]["openverse_id"],
                              *[item["openverse_id"] for item in result["stories"]]}), 4)
        self.assertEqual(result["sources"], ["Openverse"])
        self.assertEqual(len(list((self.root / "keyless").glob("*.jpg"))), 4)

    def test_search_results_are_cached_for_24_hours(self):
        cache = self.root / "cache"
        first = acquisition._search("man journal desk", "vertical", "key", cache, self._opener)
        calls_after_first = len(self.calls)
        second = acquisition._search("man journal desk", "vertical", "key", cache, self._opener)
        self.assertEqual(first, second)
        self.assertEqual(len(self.calls), calls_after_first)


if __name__ == "__main__":
    unittest.main()

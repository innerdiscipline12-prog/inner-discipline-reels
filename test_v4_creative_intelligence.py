"""Tests for V4 format-aware creative intelligence."""
import unittest

import performance_intelligence as pi
import v4_creative_intelligence as ci


def observation(fmt, index, topic, extra_tags, metrics):
    tags = {"topic": topic, **extra_tags}
    return pi.make_observation(
        content_id=f"{fmt}-{index}",
        platform="facebook",
        format_name=fmt,
        published_at="2026-12-01T10:00:00Z",
        tags=tags,
        metrics={name: pi.metric(value, source="test_fixture") for name, value in metrics.items()},
        provenance={"kind": "test_fixture", "verified": True},
    )


class CreativeIntelligenceTests(unittest.TestCase):
    def make_store(self):
        store = {"schema_version": 1, "observations": []}
        for i in range(5):
            store["observations"].append(observation(
                "reel", i, "self_control",
                {"creative_angle": "private_decisions", "hook_family": "mirror"},
                {"average_watch_pct": 65 + i},
            ))
            store["observations"].append(observation(
                "photo", i, "ownership",
                {"creative_angle": "honest_self_review", "hook_family": "direct_statement"},
                {"reach": 1000, "reactions": 50 + i, "comments": 10, "shares": 5},
            ))
            store["observations"].append(observation(
                "story", i, "accountability",
                {"creative_angle": "daily_check", "hook_family": "question"},
                {"completion_rate": 70 + i},
            ))
        return store

    def test_returns_three_distinct_format_briefs(self):
        result = ci.build_creative_briefs(self.make_store())
        briefs = result["briefs"]
        self.assertEqual(set(briefs), {"reel", "photo", "story"})
        self.assertEqual(len({briefs[name]["format"] for name in briefs}), 3)
        self.assertEqual(len({briefs[name]["topic"] for name in briefs}), 3)

    def test_reel_has_seven_stage_progression(self):
        reel = ci.build_creative_briefs(self.make_store())["briefs"]["reel"]
        self.assertEqual(len(reel["structure"]["progression"]), 7)
        self.assertTrue(reel["structure"]["hook"])
        self.assertTrue(reel["structure"]["payoff"])
        self.assertTrue(reel["structure"]["cta"])

    def test_photo_and_story_have_format_specific_structures(self):
        briefs = ci.build_creative_briefs(self.make_store())["briefs"]
        self.assertIn("image_text", briefs["photo"]["structure"])
        self.assertIn("caption", briefs["photo"]["structure"])
        self.assertEqual(len(briefs["story"]["structure"]["frames"]), 3)
        self.assertEqual(
            [frame["role"] for frame in briefs["story"]["structure"]["frames"]],
            ["hook", "reflection", "action"],
        )

    def test_insufficient_data_stays_in_exploration(self):
        result = ci.build_creative_briefs({"observations": []})
        self.assertTrue(all(item["mode"] == "exploration" for item in result["briefs"].values()))

    def test_story_exploration_propagates_dark_cinematic_direction_to_each_frame(self):
        story = ci.build_creative_briefs({"observations": []})["briefs"]["story"]
        self.assertIn("dark cinematic", story["visual_direction"])
        self.assertEqual(len(story["structure"]["frames"]), 3)
        hook, reflection, action = story["structure"]["frames"]
        for frame in story["structure"]["frames"]:
            self.assertEqual(frame["visual_direction"], story["visual_direction"])
            self.assertIn("notebook", frame["avoid_visual_tags"])
        self.assertIn("african", hook["require_visual_tags_any"])
        self.assertIn("african", reflection["require_visual_tags_any"])
        self.assertEqual(action["require_visual_tags_any"], ["man", "male", "men"])
        hook, reflection, action = story["structure"]["frames"]
        self.assertIn("teal", hook["avoid_visual_tags"])
        self.assertNotIn("teal", reflection["avoid_visual_tags"])
        self.assertIn("boxing", action["avoid_visual_tags"])
        self.assertNotIn("boxing", reflection["avoid_visual_tags"])
        self.assertEqual(
            reflection["visual_search_query"],
            "African male hooded portrait, dark low-key cinematic lighting",
        )
        self.assertIn("dark industrial gym", action["visual_search_query"])
        self.assertIn("lifting weights", action["visual_search_query"])
        self.assertIn("African man", action["visual_search_query"])
        self.assertIn("boxing", action["avoid_visual_tags"])
        self.assertLessEqual(len(action["visual_search_query"]), 100)

    def test_format_profiles_do_not_cross_contaminate(self):
        store = self.make_store()
        reel = pi.build_generation_profile(store, format_name="reel")
        photo = pi.build_generation_profile(store, format_name="photo")
        story = pi.build_generation_profile(store, format_name="story")
        self.assertEqual(reel["signal_metrics"], ["average_watch_pct"])
        self.assertEqual(photo["signal_metrics"], ["engagement_rate"])
        self.assertEqual(story["signal_metrics"], ["completion_rate"])

    def test_no_render_or_publish_side_effects(self):
        result = ci.build_creative_briefs(self.make_store())
        self.assertFalse(result["publishing_enabled"])
        for brief in result["briefs"].values():
            self.assertFalse(brief["rendered"])
            self.assertFalse(brief["published"])

    def test_brief_has_visual_and_emotional_direction(self):
        briefs = ci.build_creative_briefs(self.make_store())["briefs"]
        for brief in briefs.values():
            self.assertTrue(brief["emotional_angle"])
            self.assertTrue(brief["visual_direction"])
            self.assertTrue(brief["hook_family"])


if __name__ == "__main__":
    unittest.main()
